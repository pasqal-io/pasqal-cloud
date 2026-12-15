## Log in with the `pasqal-cloud` command

The recommended way to authenticate is to log in once from a terminal, with the usual
Pasqal Cloud login page:

```bash
pasqal-cloud auth login            # opens the browser
pasqal-cloud auth login --device   # no browser: shows a code to enter on a phone or laptop
```

`--device` prints a URL and a code: open the URL on any device with a browser, enter the
code and log in there. The command waits until the login completes.

After that, Python code needs no credentials, only a project ID you are a member of. The
jobs created through the connection are billed to this project:

```python
from pasqal_cloud import PasqalCloudConnection

connection = PasqalCloudConnection(project_id="your_project_id")
```

This logs you in to the European (`fr`) platform, the default. To use another region, see
[Log in to another region](#log-in-to-another-region).

To manage your login:

```bash
pasqal-cloud auth status   # show who you are logged in as
pasqal-cloud auth logout   # log out
```

`pasqal-cloud` is also available as `python -m pasqal_cloud`, e.g. when the scripts
folder of your Python environment is not on your `PATH`.

Your login is stored in `~/.pasqal/cloud-credentials.json`, readable only by you. Use
`pasqal-cloud auth logout` rather than deleting it.

If you are not logged in, or your login expired or was revoked, the SDK raises an error
giving the command to run to log in again.

### Which login to use where

| Situation | How to log in |
| --- | --- |
| Laptop | `pasqal-cloud auth login` |
| Remote machine without browser (SSH) | `pasqal-cloud auth login --device` |
| HPC / Slurm jobs | `pasqal-cloud auth login --device` on the login node, before submitting |
| Jupyter notebook | `!pasqal-cloud auth login --device` in a cell |
| Automated scripts, CI | a service account, see [below](#log-in-with-a-service-account) |

!!! tip "Long Slurm jobs"

    To be safe, log in just before submitting your jobs. If the queue is long, keep an eye
    on it and log in again before your jobs start.

### Log in to another region

Two regions are available: `fr` (Europe, the default) and `sa` (Saudi Arabia). Each region
has its own login, so log in once per region you use.

The `pasqal-cloud` command works on the active profile. The built-in `fr` and `sa`
profiles target the production platform of each region. Activate one before logging in:

```bash
pasqal-cloud profile activate sa
pasqal-cloud auth login
```

Switch back with `pasqal-cloud profile activate fr`. `pasqal-cloud auth status` lists your
logins and marks the one of the active profile.

In Python, the `region` argument selects the profile of that region, whatever the active
profile is:

```python
from pasqal_cloud import PasqalCloudConnection

connection = PasqalCloudConnection(project_id="your_project_id", region="sa")
```

Without `region`, the connection targets the active profile.

!!! warning

    A connection without `region` targets whichever profile is active at the time.
    Activating another profile, for example from the `pasqal-cloud` command, silently
    changes the region your scripts and notebooks target. **If you work with several
    regions, always pass `region` when creating the connection**, so that each one targets
    the region you expect.

## Log in with a service account

Scripts running without a user, e.g. in CI, authenticate with the client ID and secret of
a service account:

```python
import os

from pasqal_cloud import PasqalCloudConnection
from pasqal_cloud.authentication import ClientCredentialsTokenProvider

connection = PasqalCloudConnection(
    project_id="your_project_id",
    token_provider=ClientCredentialsTokenProvider(
        client_id=os.environ["PASQAL_CLOUD_CLIENT_ID"],
        client_secret=os.environ["PASQAL_CLOUD_CLIENT_SECRET"],
    ),
)
```

The token is requested from the `region` of the connection, or from the active profile
without `region`.

!!! warning

    Never put the client secret directly in code: read it from an environment variable
    or a secret manager.

## Log in with a username and password

Logging in with a password is still supported, e.g. for automated tests. It does not work
for accounts enrolled in MFA: use `pasqal-cloud auth login` instead.

```python
from pasqal_cloud import PasqalCloudConnection

connection = PasqalCloudConnection(
    username="your_username",  # Your username or email on the Pasqal platform.
    password="your_password",  # Your password on the Pasqal platform.
    project_id="your_project_id",
)
```

!!! warning

    Never put your password directly in code. Use environment variables
    to avoid leaking passwords by mistake when pushing your code.

The password can be omitted: you are then prompted for it in your terminal when running
your script.

```python
connection = PasqalCloudConnection(username="your_username", project_id="your_project_id")
```

## Use a custom token provider (developers only)

You can define a custom class to provide the token.
For example, if you have a token, you can use it to authenticate with our APIs:

```python
from pasqal_cloud import PasqalCloudConnection
from pasqal_cloud.authentication import TokenProvider

class CustomTokenProvider(TokenProvider):
    def get_token(self):
        return "your-token"  # Replace this value with your token


connection = PasqalCloudConnection(token_provider=CustomTokenProvider(), project_id="your_project_id")
```

## OVHConnection

For OVH users, authentication is handled via the `PASQAL_PULSER_ACCESS_TOKEN` environment variable.
No username or password is required.

```bash
export PASQAL_PULSER_ACCESS_TOKEN="your-access-token"
```

```python
from pasqal_cloud import OVHConnection

connection = OVHConnection()
```
