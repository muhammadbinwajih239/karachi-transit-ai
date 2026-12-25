# Security Policy

## Reporting a vulnerability

Please do not publish API keys, passwords, tokens, private user information, or exploit details in a public issue.

Use GitHub's **Report a vulnerability** option in the repository's Security tab when private vulnerability reporting is available. If that option is unavailable, contact the repository owner through their GitHub profile and share only the minimum information needed to explain the issue.

## Credential handling

- Keep Gemini API keys in a local `.env` file or a supported secrets manager.
- Never commit `.env`, Streamlit secrets, access tokens, or credentials.
- If a credential is accidentally exposed, revoke or rotate it immediately. Deleting the file in a later commit does not make an exposed credential safe.
- Use GitHub Actions secrets for credentials required by automation. Do not print secret values in logs.

## Supported scope

Please report security issues affecting this repository's application code, configuration, dependencies, or CI workflow.
