# Week 7 — REST API and Network Automation

Student ID suffix: 4919
IPv4 block: 10.19.0.0/16

## Practical Lab Wrap-up

### 1. Docker network inspection

The apilab network uses the bridge driver with subnet
172.18.0.0/16 and gateway 172.18.0.1. The API and client
containers have IP addresses 172.18.0.2 and 172.18.0.3,
respectively. Each container has its own network namespace
and connects to a Linux bridge through a veth pair.
Docker DNS allows the client to access the API by name.

### 2. HTTP status codes

| Status | Client action |
|---|---|
| 400 | Correct the malformed request. |
| 403 | Obtain the required permissions. |
| 404 | Check the URL or resource ID. |
| 405 | Use an allowed HTTP method. |
| 409 | Resolve the conflict. |
| 422 | Correct the invalid data. |
| 429 | Wait according to Retry-After and retry. |

The client should not automatically retry 400, 403, 404,
405, 409 or 422 without resolving the underlying problem.

### 3. Idempotency and safe retries

The naive script retried POST requests after responses
were lost, although the server had already created the
ACL entries. Four executions created nine entries,
including five unwanted duplicates.

The safe script generates an Idempotency-Key using
uuid.uuid4() before the retry loop. All retries reuse
the same key, allowing the server to return the original
result without creating another entry. Four executions
created exactly four entries.

A new key for each attempt would make every retry
appear to be a new operation.

### 4. Inventory retrieval

In Step 5, 219 devices were retrieved across 22 pages
using 29 HTTP requests. The additional requests included
one login, one 429 retry and five 503 retries.

In Step 6, 37 requests were required because of the
stricter rate limit and token expiration. The client
automatically reauthenticated twice and successfully
retrieved all 219 devices.

### 5. OpenAPI documentation

The maximum device page size is 50. The ACL entry
endpoint supports GET and DELETE. Reusing an
Idempotency-Key with a different body returns 422.

The documentation also revealed the site query parameter.
Using site=penang&limit=50, I retrieved all 55 Penang
devices across two pages.


## Assignment E4 — Implementation Explanation

### 1. How does sync.py decide what to change?

The script reads intent.yaml and retrieves the current
VLAN and ACL configurations from the API. It compares
the desired state with the current state to generate
a plan containing only the necessary changes.

For example, VLAN 40 was created because it did not
exist in the API. VLAN 10 was renamed from users to
staff because its existing name differed from the
desired name. VLAN 99 was deleted because it was not
included in the intent. VLAN 1 was preserved.

The guests-no-ssh ACL entry was created because no
matching entry existed. Existing ACL entries are
compared using their configuration fields rather
than their server-generated IDs.

### 2. Why are the requests safe to retry?

GET is safe to retry because it only retrieves data.
PUT is idempotent because repeating the same request
sets the VLAN to the same desired configuration.
DELETE is also idempotent because the resource remains
absent after repeated requests. A 404 after DELETE
is accepted because the resource is already absent.

POST requests that create ACL entries use an
Idempotency-Key to prevent duplicate entries.
Authentication requests can be repeated because
obtaining another token does not change the VLAN
or ACL configuration.

For 429 responses, the script waits according to
Retry-After. For 503 errors and lost responses,
it uses exponential backoff with random jitter.
For 401 responses, it obtains a new token.
Other unexpected HTTP errors stop the execution.

### 3. VLAN PUT versus ACL POST

VLANs have known IDs, allowing PUT requests to create
or update a specific resource. ACL entries receive
their IDs from the server, so POST is required.

The script generates a UUID using uuid.uuid4()
for each planned ACL creation before sending the
first request. All retries of that operation reuse
the same key.

Generating a new key for every retry could create
duplicate ACL entries when a response is lost.
Using the same key for every run could incorrectly
replay an earlier operation or cause a 422 error
when the request body changes.

### 4. Concurrent synchronization

If two users run sync.py with different intents at
the same time, their changes may conflict. Both
scripts could generate plans from outdated state,
causing one script to overwrite or delete resources
created by the other.

The API would need concurrency controls such as
configuration locking, version numbers, ETags
with If-Match, or atomic transactions to prevent
conflicting updates.

Idempotency alone does not solve concurrency issues.

### 5. Credential management

The script obtains its username and password from
the LAB_USERNAME and LAB_PASSWORD environment
variables. The API URL is configurable through
LAB_API_URL.

Authentication tokens are obtained dynamically
and stored in memory during execution. No actual
authentication token or password is hardcoded in
sync.py. Repository files must be checked before
committing to ensure that credentials are not
accidentally included.

## Assignment Testing Results

| Test | Result |
|---|---|
| Dry run | 12 planned changes, 0 writes |
| Apply under chaos | 12 changes, 12 writes |
| Final VLAN configuration | 7 VLANs including VLAN 1 |
| Final ACL configuration | 5 entries, no duplicates |
| Second run | 0 changes, audit remained at 12 writes |
| Token expiry | 2 token renewals and 7 rate-limit responses |
| Final verification | API matches intent |

The chaos test required 27 HTTP requests.
The second run required 6 HTTP requests without
any additional configuration writes.
The token expiry test required 28 HTTP requests.

All four evidence files are available in evidence/.
