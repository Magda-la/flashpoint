# Flow evidence over S3

From `flow/`, run the synthetic integration test (Python 3.12 via uv, no Docker):

```sh
FLOW="$PWD/target/release/flashpoint-flow" uv run --no-project --python 3.12 \
  --with 'moto[server]==5.2.7' --with boto3==1.44.23 python fabric/test_s3.py -v
```

Use an existing release binary or omit `FLOW` for transport tests alone. The test starts an ephemeral Moto server on `127.0.0.1`, creates a synthetic bucket, pushes evidence, removes the publisher copy and pulls in a separate process and directory. With `FLOW`, it also runs and verifies the downloaded plan. No real credentials or buckets are needed.

## Operator interface

Supply the same trusted v1 plan separately to both machines. Each `objects` entry with a `sha256` refers to raw, nonblank UTF-8 bytes in `objects/<64 lowercase hex digits>` beside the plan. The S3 key is identical. Inline text stays in the plan; modules and plans are never uploaded. The adapter transfers all referenced digests once each, regardless of variants. Flow remains responsible for full plan validation.

Use a private, operator-controlled working directory and trusted path ancestors. Keep credentials outside the plan and repository. Example file shape (synthetic placeholders only):

```json
{"endpoint":"https://storage.invalid","bucket":"synthetic-flow","region":"us-east-1","access_key":"example","secret_key":"example"}
```

Optional `session_token` for temporary credentials. Use an owner-only regular file (0600 or 0400, no symlinks, additional links or shared ACLs) in a private directory. Endpoints must be bare HTTPS origins with certificate verification; only literal loopback IPs may use HTTP. The bucket must already exist. Require path-style S3 with SigV4, atomic `If-None-Match: *` support and read-after-write consistency. Scope publisher permissions to GetObject and conditional PutObject on `objects/*`; give consumers GetObject only. Enforce no overwrite or deletion at the service as well: client checks are not server-side retention or authentication of the plan.

```sh
# Publisher, then consumer on its own host; paths are examples.
uv run --no-project fabric/s3_objects.py push publisher/plan.json --config "$HOME/.private/publisher.json"
uv run --no-project fabric/s3_objects.py pull consumer/plan.json --config "$HOME/.private/reader.json"
```

Push checks the source digest before PUT and reads the key back after creation or HTTP 412. Pull verifies the bytes before atomic, no-replace publication on a POSIX filesystem supporting hard links. Existing files must match. Limits: 1 MiB per external object and 64 MiB total evidence including inline and repeated references. Success prints a JSON count of distinct external objects. A failure exits non-zero and may leave earlier verified objects in place. Retry the same plan after resolving the cause; corrupt keys are never automatically replaced.
