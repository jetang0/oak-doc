# Run the API

```sh
uvicorn main:app --no-access-log --no-proxy-headers
```

Run from the `api/` directory. Access logging is disabled because uvicorn access logs can retain raw client IP addresses.

The deployed host's own request logs may retain IP addresses and must be documented in the write-up.
