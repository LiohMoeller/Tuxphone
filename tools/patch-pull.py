"""Limit transport changes to verified, direct raw pulls in the updater namespace."""
from pathlib import Path


def edit(name, old, new):
    path = Path("src/import") / name
    source = path.read_text()
    if source.count(old) != 1:
        raise SystemExit(f"Review systemd source change in {path}: {old}")
    path.write_text(source.replace(old, new))


edit("pull-job.h", "        PullJobState state;", """        PullJobState state;
        bool ota_direct;
        unsigned ota_retries;""")
edit("pull-raw.c", "        if (iovec_is_set(checksum)) {", """        if (iovec_is_set(checksum)) {
                p->raw_job->ota_direct = local && FLAGS_SET(flags, IMPORT_DIRECT) &&
                        (startswith(url, "https://") || startswith(url, "http://"));""")
edit("pull-job.c", "        if (!strv_isempty(j->old_etags)) {", """        if (j->ota_direct &&
            sym_curl_easy_setopt(easy, CURLOPT_HTTP_VERSION, (long) CURL_HTTP_VERSION_1_1) != CURLE_OK)
                return -EIO;

        if (!strv_isempty(j->old_etags)) {""")
edit("pull-job.c", "        if (result != CURLE_OK)", """        /* Direct raw opens the destination afresh, truncating files or seeking
         * back to the original partition offset. Keep the expected digest. */
        long ota_status = 0;
        if (j->ota_direct && j->ota_retries < 2 &&
            sym_curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &ota_status) == CURLE_OK &&
            (ota_status == 0 || (ota_status >= 200 && ota_status < 300)) &&
            IN_SET(result, CURLE_PARTIAL_FILE, CURLE_RECV_ERROR, CURLE_OPERATION_TIMEDOUT,
                   CURLE_COULDNT_CONNECT, CURLE_GOT_NOTHING, CURLE_SEND_ERROR)) {
                j->ota_retries++;
                log_warning("Interrupted OTA transfer (%s), restarting (%u/2).",
                            sym_curl_easy_strerror(result), j->ota_retries);
                pull_job_close_disk_fd(j);
                j->progress_percent = 0;
                j->start_usec = now(CLOCK_MONOTONIC);
                j->last_status_usec = 0;
                r = pull_job_restart(j, NULL);
                if (r < 0)
                        return pull_job_finish(j, r);
                return 0;
        }

        if (result != CURLE_OK)""")
