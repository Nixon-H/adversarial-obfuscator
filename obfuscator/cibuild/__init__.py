"""Provider-independent native binary build/distribution infrastructure.

Subsystems:
- manifest: compatibility manifest schema, environment probing, validation.
- providers: common CI provider interface (GitHub Actions, GitLab CI).
- auth: authentication discovery (existing CLI sessions, user credentials).
- cache: local artifact cache with provenance metadata.
- selection: verified-binary selection and acquisition policies.
"""
