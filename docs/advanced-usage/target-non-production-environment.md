# Target a non-production environment

To switch between the production regions, see
[Authentication](authentication.md#log-in-to-another-region).

This is intended for package developers or users who have been given access to non-prod
environments of the Pasqal cloud platform.

Environments are described by config profiles, stored in `~/.pasqal/config.json`.
Create a profile for another environment, it prompts for its `issuer`,
`client_id`, `audience`, `core_url` and `account_url`:

```bash
pasqal-cloud profile create preprod-sa
```

Then select it like the built-in profiles, for example:

```bash
pasqal-cloud profile activate preprod-sa
pasqal-cloud auth login
```

```python
from pasqal_cloud import PasqalCloudConnection

connection = PasqalCloudConnection(project_id="your_project_id")
```

`pasqal-cloud profile show` shows the values of the active profile,
`pasqal-cloud profile edit <name>` changes them and
`pasqal-cloud profile list` lists the profiles.

Each profile has its own login. `pasqal-cloud auth status` lists the cached logins and
marks the one of the selected profile.

!!! note "Deprecated arguments"

    The `endpoints`, `auth_config` and `auth0` arguments are deprecated: use `region`
    and `pasqal-cloud profile` instead.
