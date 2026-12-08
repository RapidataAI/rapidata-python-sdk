from __future__ import annotations

import signal
import time
import threading
import uuid
from typing import Callable, TYPE_CHECKING

from opentelemetry import context as otel_context

from rapidata.rapidata_client.config import logger, rapidata_config
from rapidata.rapidata_client.config._backoff import backoff_delay
from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload
from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader
from rapidata.api_client.models.batch_upload_url_status import BatchUploadUrlStatus
from rapidata.api_client.models.create_batch_upload_endpoint_input import (
    CreateBatchUploadEndpointInput,
)
from rapidata.api_client.models.compression_override import CompressionOverride

POLL_FAILURE_GRACE_SECONDS = 60.0

if TYPE_CHECKING:
    from rapidata.service.openapi_service import OpenAPIService
    from rapidata.api_client.models.get_batch_upload_status_endpoint_output import (
        GetBatchUploadStatusEndpointOutput,
    )


class BatchAssetUploader:
    """
    Handles batch uploading of URL assets using the batch upload API.

    This class submits URLs in batches, polls for completion, and updates
    the shared URL cache with successful uploads.
    """

    def __init__(self, openapi_service: OpenAPIService) -> None:
        self.openapi_service = openapi_service
        self.asset_uploader = AssetUploader(openapi_service)
        self.url_cache = AssetUploader._url_cache
        self._interrupted = False
        self._stop_reason: Exception | None = None
        self._processed_batches: set[str] = set()

    def drain_warnings(self):
        """Return backend warnings gathered from batch items and clear them."""
        return self.asset_uploader.drain_warnings()

    def batch_upload_urls(
        self,
        urls: list[str],
        progress_callback: Callable[[int], None] | None = None,
        completion_callback: Callable[[list[str]], None] | None = None,
    ) -> list[FailedUpload[str]]:
        """
        Upload URLs in batches. Returns list of failed uploads.
        Successful uploads are cached automatically.

        Batches are submitted concurrently with polling - polling starts as soon
        as the first batch is submitted, allowing progress to be visible immediately.

        Args:
            urls: List of URLs to upload.
            progress_callback: Optional callback to report progress (called with number of newly completed items).
            completion_callback: Optional callback to notify when URLs complete (called with list of successful URLs).

        Returns:
            List of FailedUpload instances for any URLs that failed.
        """
        if not urls:
            return []

        # Reset state from previous runs
        self._interrupted = False
        self._stop_reason = None
        self._processed_batches = set()
        self.asset_uploader.drain_warnings()

        # Generate a correlation ID for this upload session so we can poll
        # by correlation ID instead of passing all batch IDs as query params
        correlation_id = str(uuid.uuid4())

        # Snapshot the compression override once so every batch in this run is
        # submitted with the same setting, matching the compression-aware cache
        # key get_url_cache_key already produces.
        compression_override = self._compression_override()

        # Split into batches
        batches = self._split_into_batches(urls)

        # Thread-safe collections for concurrent submission and polling
        batch_ids_lock = threading.Lock()
        batch_ids: list[str] = []
        batch_to_urls: dict[str, list[str]] = {}
        submission_failures: list[FailedUpload[str]] = []
        submission_complete = threading.Event()

        # Capture the current OpenTelemetry context before creating threads
        current_context = otel_context.get_current()

        try:
            # Submit batches in background thread
            def submit_batches_background():
                """Submit all batches and signal completion."""
                token = otel_context.attach(current_context)
                try:
                    for batch_idx, batch in enumerate(batches):
                        # Check if interrupted before submitting next batch
                        if self._interrupted:
                            logger.debug("Batch submission stopped due to interruption")
                            break

                        try:
                            result = self.openapi_service.asset.batch_upload_api.asset_batch_upload_post(
                                create_batch_upload_endpoint_input=CreateBatchUploadEndpointInput(
                                    urls=batch,
                                    correlationId=correlation_id,
                                    compression=compression_override,
                                )
                            )
                            batch_id = result.batch_upload_id

                            # Add to shared collections (thread-safe)
                            with batch_ids_lock:
                                batch_ids.append(batch_id)
                                batch_to_urls[batch_id] = batch

                            logger.debug(
                                f"Submitted batch {batch_idx + 1}/{len(batches)}: {batch_id}"
                            )
                        except Exception as e:
                            logger.error(f"Failed to submit batch {batch_idx + 1}: {e}")
                            with batch_ids_lock:
                                submission_failures.extend(
                                    FailedUpload.from_exception(url, e) for url in batch
                                )

                    # Signal that all batches have been submitted
                    submission_complete.set()
                    with batch_ids_lock:
                        logger.info(
                            f"Successfully submitted {len(batch_ids)}/{len(batches)} batches"
                        )
                finally:
                    otel_context.detach(token)

            # Start background submission
            submission_thread = threading.Thread(
                target=submit_batches_background, daemon=True
            )
            submission_thread.start()

            # Wait for at least one batch to be submitted before starting poll
            while len(batch_ids) == 0 and not submission_complete.is_set():
                time.sleep(0.5)

            if len(batch_ids) == 0:
                logger.error("No batches were successfully submitted")
                return submission_failures or self._create_submission_failures(urls)

            # Poll until complete (will handle dynamically growing batch list)
            failures = self._poll_until_complete(
                batch_ids,
                batch_to_urls,
                batch_ids_lock,
                submission_complete,
                correlation_id,
                progress_callback,
                completion_callback,
            )
            failures.extend(submission_failures)
            if self._stop_reason is not None:
                # Wait for the submitter to stop, so that no batch appears after the count below.
                submission_thread.join()
                failures.extend(
                    self._create_stopped_failures(urls, batch_to_urls, failures)
                )
            return failures

        except KeyboardInterrupt:
            logger.warning("Batch upload interrupted by user (Ctrl+C)")
            self._interrupted = True
            raise  # Re-raise to propagate interruption

        finally:
            # Cleanup: abort batches if interrupted
            if self._interrupted:
                self._abort_batches(batch_ids, batch_ids_lock)

    @staticmethod
    def _compression_override() -> CompressionOverride | None:
        """Build the batch-request compression override from the current config.

        Returns ``None`` when nothing is overridden so the request shape is
        unchanged. ``enabled=False`` skips both image and video compression
        server-side, keeping the batch's original media.
        """
        compression = rapidata_config.upload.compression
        if compression is None or not compression.is_set():
            return None
        return CompressionOverride(
            enabled=compression.enabled,
            quality=compression.quality,
            maxDimension=compression.max_dimension,
        )

    def _split_into_batches(self, urls: list[str]) -> list[list[str]]:
        """Split URLs into batches of configured size."""
        batch_size = rapidata_config.upload.batchSize
        batches = [urls[i : i + batch_size] for i in range(0, len(urls), batch_size)]
        logger.info(f"Submitting {len(urls)} URLs in {len(batches)} batch(es)")
        return batches

    def _poll_until_complete(
        self,
        batch_ids: list[str],
        batch_to_urls: dict[str, list[str]],
        batch_ids_lock: threading.Lock,
        submission_complete: threading.Event,
        correlation_id: str,
        progress_callback: Callable[[int], None] | None,
        completion_callback: Callable[[list[str]], None] | None,
    ) -> list[FailedUpload[str]]:
        """
        Poll batches until all complete. Process batches incrementally as they complete.

        Supports concurrent batch submission - will poll currently submitted batches
        and continue until all batches are submitted and completed.

        Args:
            batch_ids: Shared list of batch IDs (grows as batches are submitted).
            batch_to_urls: Shared mapping from batch_id to list of URLs in that batch.
            batch_ids_lock: Lock protecting batch_ids and batch_to_urls.
            submission_complete: Event signaling all batches have been submitted.
            correlation_id: Correlation ID shared by all batches in this upload session.
            progress_callback: Optional callback to report progress.
            completion_callback: Optional callback to notify when URLs complete.

        Returns:
            List of FailedUpload instances for any URLs that failed.
        """
        poll_interval = rapidata_config.upload.batchPollInterval

        last_completed = 0
        consecutive_poll_failures = 0
        failing_since: float | None = None
        start_time = time.time()
        all_failures: list[FailedUpload[str]] = []

        while True:
            # Check for interruption at start of each iteration
            if self._interrupted:
                logger.debug("Polling stopped due to interruption")
                break

            # Read before the snapshot: once this is set no batch id is added, so the snapshot is final.
            all_submitted = submission_complete.is_set()

            # Get current batch IDs (thread-safe)
            with batch_ids_lock:
                current_batch_ids = batch_ids.copy()
                total_batches_submitted = len(current_batch_ids)

            if not current_batch_ids:
                # No batches yet, wait a bit
                time.sleep(poll_interval)
                continue

            logger.debug(
                f"Polling {total_batches_submitted} submitted batch(es) for completion"
            )
            try:
                status = self.openapi_service.asset.batch_upload_api.asset_batch_upload_status_get(
                    correlation_id=correlation_id
                )
                consecutive_poll_failures = 0
                failing_since = None

                # Process newly completed batches
                for batch_id in status.completed_batches:
                    if batch_id not in self._processed_batches:
                        successful_urls, failures = self._process_single_batch(
                            batch_id, batch_to_urls
                        )
                        self._processed_batches.add(batch_id)
                        all_failures.extend(failures)

                        # Notify callback with completed URLs
                        if completion_callback and successful_urls:
                            completion_callback(successful_urls)

                # Update progress
                self._update_progress(status, last_completed, progress_callback)
                last_completed = status.completed_count + status.failed_count

                # Check if we're done:
                # 1. All batches have been submitted
                # 2. All submitted batches have been processed
                if all_submitted and len(self._processed_batches) == len(
                    current_batch_ids
                ):
                    elapsed = time.time() - start_time
                    logger.info(
                        f"All batches completed in {elapsed:.1f}s: "
                        f"{status.completed_count} succeeded, {status.failed_count} failed"
                    )
                    return all_failures

                # Wait before next poll
                time.sleep(poll_interval)

            except Exception as e:
                logger.error(f"Error polling batch status: {e}")
                consecutive_poll_failures += 1
                if failing_since is None:
                    failing_since = time.monotonic()
                failing_for = time.monotonic() - failing_since
                if failing_for >= POLL_FAILURE_GRACE_SECONDS:
                    logger.error(
                        "Stopping the batch upload: the status call kept failing for "
                        f"{failing_for:.0f}s ({consecutive_poll_failures} calls in a row)"
                    )
                    self._stop_reason = e
                    self._interrupted = True
                    break
                retry_delay = backoff_delay(consecutive_poll_failures - 1)
                time.sleep(min(retry_delay, POLL_FAILURE_GRACE_SECONDS - failing_for))

        # Return failures collected so far (reached via break on interruption)
        return all_failures

    def _update_progress(
        self,
        status: GetBatchUploadStatusEndpointOutput,
        last_completed: int,
        progress_callback: Callable[[int], None] | None,
    ) -> None:
        """Update progress callback if provided."""
        if progress_callback:
            new_completed = status.completed_count + status.failed_count
            if new_completed > last_completed:
                progress_callback(new_completed - last_completed)

    def _process_single_batch(
        self, batch_id: str, batch_to_urls: dict[str, list[str]]
    ) -> tuple[list[str], list[FailedUpload[str]]]:
        """
        Fetch and cache results for a single batch.

        Args:
            batch_id: The batch ID to process.
            batch_to_urls: Mapping from batch_id to list of URLs in that batch.

        Returns:
            Tuple of (successful_urls, failed_uploads).
        """
        successful_urls: list[str] = []
        failed_uploads: list[FailedUpload[str]] = []

        try:
            result = self.openapi_service.asset.batch_upload_api.asset_batch_upload_batch_upload_id_get(
                batch_upload_id=batch_id
            )

            # Process each URL in the batch result
            for item in result.items:
                # Per-item warnings (e.g. "video longer than 25 seconds") ride
                # alongside an otherwise-successful upload. Read defensively:
                # the field is only present once the asset service exposing it
                # is deployed. See _record_warnings.
                self.asset_uploader._record_warnings(
                    item.url, getattr(item, "warnings", None)
                )

                if item.status == BatchUploadUrlStatus.COMPLETED:
                    # Cache successful upload using proper API
                    if item.file_name is not None:
                        cache_key = self.asset_uploader.get_url_cache_key(item.url)
                        self.url_cache.set(cache_key, item.file_name)
                        successful_urls.append(item.url)
                        logger.debug(
                            f"Cached successful upload: {item.url} -> {item.file_name}"
                        )
                    else:
                        logger.warning(
                            f"Batch upload completed but file_name is None for URL: {item.url}"
                        )
                        failed_uploads.append(
                            FailedUpload(
                                item=item.url,
                                error_type="BatchUploadFailed",
                                error_message="Upload completed but file_name is None",
                            )
                        )
                else:
                    # Track failure. stage / upstream_http_status are populated
                    # by the asset service for remote-URL ingestion failures and
                    # let callers see the failed stage without parsing the message.
                    failed_uploads.append(
                        FailedUpload(
                            item=item.url,
                            error_type="BatchUploadFailed",
                            error_message=item.error_message
                            or "Unknown batch upload error",
                            stage=item.stage,
                            http_status=item.upstream_http_status,
                        )
                    )
                    logger.warning(
                        f"URL failed in batch: {item.url} - {item.error_message}"
                    )

        except Exception as e:
            logger.error(f"Failed to fetch results for batch {batch_id}: {e}")
            # Create individual FailedUpload for each URL in the failed batch
            # Use from_exception to extract proper error reason from RapidataError
            if batch_id in batch_to_urls:
                for url in batch_to_urls[batch_id]:
                    failed_uploads.append(FailedUpload.from_exception(url, e))
            else:
                # Fallback if batch_id not found in mapping
                failed_uploads.append(
                    FailedUpload.from_exception(f"batch_{batch_id}", e)
                )

        if successful_urls:
            logger.debug(
                f"Batch {batch_id}: {len(successful_urls)} succeeded, {len(failed_uploads)} failed"
            )

        return successful_urls, failed_uploads

    def _create_submission_failures(self, urls: list[str]) -> list[FailedUpload[str]]:
        """Create FailedUpload instances for all URLs when submission fails."""
        return [
            FailedUpload(
                item=url,
                error_type="BatchSubmissionFailed",
                error_message="Failed to submit any batches",
            )
            for url in urls
        ]

    def _create_stopped_failures(
        self,
        urls: list[str],
        batch_to_urls: dict[str, list[str]],
        failures: list[FailedUpload[str]],
    ) -> list[FailedUpload[str]]:
        """Create FailedUpload instances for every URL a stopped upload left without an outcome."""
        settled = {failure.item for failure in failures}
        for batch_id in self._processed_batches:
            settled.update(batch_to_urls.get(batch_id, []))
        return [
            FailedUpload.from_exception(url, self._stop_reason)
            for url in urls
            if url not in settled
        ]

    def _abort_batches(
        self,
        batch_ids: list[str],
        batch_ids_lock: threading.Lock,
    ) -> None:
        """
        Abort incomplete batches by calling the abort endpoint.

        This method is called during cleanup when the upload process is interrupted.
        It attempts to abort all batches that were successfully submitted but not yet completed.

        Args:
            batch_ids: Shared list of batch IDs (thread-safe access required).
            batch_ids_lock: Lock protecting batch_ids list.
        """
        # Ignore Ctrl+C during abort — cleanup must finish
        is_main = threading.current_thread() is threading.main_thread()
        original_handler = None
        if is_main:
            original_handler = signal.getsignal(signal.SIGINT)
            signal.signal(signal.SIGINT, signal.SIG_IGN)

        try:
            # Get snapshot of current batch IDs, excluding already-completed batches
            with batch_ids_lock:
                batches_to_abort = [
                    b for b in batch_ids if b not in self._processed_batches
                ]

            if not batches_to_abort:
                logger.info("No batches to abort")
                return

            logger.info(
                f"Aborting {len(batches_to_abort)} batch(es) due to interruption..."
            )

            abort_successes = 0
            abort_failures = 0

            for batch_id in batches_to_abort:
                try:
                    self.openapi_service.asset.batch_upload_api.asset_batch_upload_batch_upload_id_abort_post(
                        batch_upload_id=batch_id
                    )
                    abort_successes += 1
                    logger.debug(f"Successfully aborted batch: {batch_id}")
                except Exception as e:
                    abort_failures += 1
                    logger.warning(f"Failed to abort batch {batch_id}: {e}")

            logger.info(
                f"Batch abort completed: {abort_successes} succeeded, {abort_failures} failed"
            )
        finally:
            if is_main and original_handler is not None:
                signal.signal(signal.SIGINT, original_handler)
