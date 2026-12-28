"""Universal credential discovery engine for local host tools."""

import base64
import json
import os
import re
from typing import Any, Dict, List, Optional


def email_from_id_token(token: Any) -> str:
    """The e-mail claim of an ID token, read without checking the signature.

    It only answers whose login a file of this machine holds.
    """
    if not isinstance(token, str) or token.count(".") != 2:
        return ""
    body = token.split(".")[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return str(claims.get("email") or "")
    except (ValueError, TypeError, AttributeError):
        return ""


def same_account(data: Dict[str, Any], email: Any, host: Dict[str, Any]) -> bool:
    """Whether a login found on the host is the account of a connection.

    A file holds ONE login. Written into another account of the same provider it
    destroys that account's refresh token, which only a new sign-in brings back.
    So it counts for a connection that already holds the same refresh token, or
    that names the same account.
    """
    host_refresh = host.get("refreshToken") or host.get("refresh_token")
    if host_refresh and data.get("refreshToken") == host_refresh:
        return True
    specific = data.get("providerSpecificData")
    specific = specific if isinstance(specific, dict) else {}
    row = (email, data.get("email"), specific.get("githubLogin"), specific.get("githubEmail"))
    login = (host.get("email"), host.get("user"),
             email_from_id_token(host.get("idToken") or host.get("id_token")))
    names = {str(value).strip().lower() for value in row if value}
    return any(str(value).strip().lower() in names for value in login if value)


class HostDiscoveryEngine:
    """
    Locates and extracts credentials from tools and CLIs installed on the host.
    Works both when running natively on the host and inside containers
    with the home directory mounted at HOST_HOME (e.g. /host).
    """

    def __init__(self, host_home: Optional[str] = None, extra_paths: Optional[List[str]] = None):
        self.host_home = self._resolve_host_home(host_home)
        self.extra_paths = extra_paths or []
        # A folder that does not exist, or that this user cannot traverse: nothing from
        # the host is read, not even through the fixed paths of the container.
        self.no_host = not (os.path.isdir(self.host_home) and os.access(self.host_home, os.X_OK))

    @staticmethod
    def _resolve_host_home(override: Optional[str] = None) -> str:
        # A given HOST_HOME is used as is, whether it exists or not. Silently swapping
        # it for another folder read the process's own one instead of the one indicated.
        provided = override or os.environ.get("HOST_HOME")
        if provided:
            return provided
        if os.path.exists("/root/host") and os.path.isdir("/root/host"):
            return "/root/host"
        if os.path.exists("/host") and os.path.isdir("/host"):
            return "/host"
        return os.path.expanduser("~")

    def _read_json(self, path: str) -> Optional[Dict[str, Any]]:
        if self.no_host or not os.path.exists(path) or not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def discover_google(self, provider: str = "") -> Optional[Dict[str, Any]]:
        """Discover tokens from Google Antigravity / Gemini CLI.

        A token only works with the OAuth client of the tool that obtained it, so
        ``provider`` narrows the search to the files of that tool.
        """
        antigravity = provider != "gemini-cli"
        gemini_cli = provider != "antigravity"
        # 1. jetski-standalone-oauth-token (Antigravity standalone token)
        jetski_candidates = ([
            os.path.join(self.host_home, ".gemini", "jetski-standalone-oauth-token"),
            os.path.join(self.host_home, ".config", "antigravity", "jetski-standalone-oauth-token"),
            "/root/.gemini/jetski-standalone-oauth-token",
        ] if antigravity else []) + self.extra_paths

        for p in jetski_candidates:
            data = self._read_json(p)
            if data:
                tok_dict = data.get("token") if isinstance(data.get("token"), dict) else data
                acc = tok_dict.get("access_token") or tok_dict.get("accessToken")
                ref = tok_dict.get("refresh_token") or tok_dict.get("refreshToken")
                if acc or ref:
                    return {
                        "source_path": p,
                        "accessToken": acc,
                        "refreshToken": ref,
                        "clientId": tok_dict.get("client_id") or data.get("client_id"),
                        "clientSecret": tok_dict.get("client_secret") or data.get("client_secret"),
                        "expiry": tok_dict.get("expiry"),
                        "email": tok_dict.get("email") or data.get("email"),
                        "idToken": tok_dict.get("id_token") or data.get("id_token"),
                    }

        # 2. oauth_creds.json
        creds_candidates = [
            path for path, wanted in (
                (os.path.join(self.host_home, ".gemini", "oauth_creds.json"), gemini_cli),
                (os.path.join(self.host_home, ".config", "antigravity", "oauth_creds.json"), antigravity),
                ("/root/.gemini/oauth_creds.json", gemini_cli),
            ) if wanted
        ]
        for p in creds_candidates:
            data = self._read_json(p)
            if data and (data.get("access_token") or data.get("refresh_token")):
                return {
                    "source_path": p,
                    "accessToken": data.get("access_token"),
                    "refreshToken": data.get("refresh_token"),
                    "clientId": data.get("client_id") or data.get("clientId"),
                    "clientSecret": data.get("client_secret") or data.get("clientSecret"),
                    "expiry": data.get("expiry_date"),
                    "email": data.get("email"),
                    "idToken": data.get("id_token"),
                }

        return None

    def discover_claude(self) -> Optional[Dict[str, Any]]:
        """Discover settings and accounts from Claude Code CLI and Anthropic."""
        # 1. settings.json inside .claude directory
        settings_path = os.path.join(self.host_home, ".claude", "settings.json")
        data = self._read_json(settings_path)
        if data and isinstance(data.get("env"), dict):
            env = data["env"]
            api_key = env.get("ANTHROPIC_API_KEY")
            if api_key:
                return {
                    "source_path": settings_path,
                    "apiKey": api_key,
                    "baseUrl": env.get("ANTHROPIC_BASE_URL"),
                    "source": "claude_settings_env",
                }

        # 2. .claude.json in home
        claude_json_path = os.path.join(self.host_home, ".claude.json")
        data = self._read_json(claude_json_path)
        if data:
            oauth_acc = data.get("oauthAccount") if isinstance(data.get("oauthAccount"), dict) else None
            return {
                "source_path": claude_json_path,
                "oauthAccount": oauth_acc,
                "has_oauth": bool(oauth_acc),
                "email": oauth_acc.get("emailAddress") if oauth_acc else None,
            }

        # 3. credentials.json
        cred_paths = [
            os.path.join(self.host_home, ".claude", "credentials.json"),
            os.path.join(self.host_home, ".config", "claude", "credentials.json"),
        ]
        for p in cred_paths:
            data = self._read_json(p)
            if data and (data.get("apiKey") or data.get("token")):
                return {
                    "source_path": p,
                    "apiKey": data.get("apiKey") or data.get("token"),
                }

        return None

    def discover_github(self) -> Optional[Dict[str, Any]]:
        """Discover credentials from GitHub CLI and GitHub Copilot."""
        # 1. Copilot hosts.json
        copilot_hosts = os.path.join(self.host_home, ".config", "github-copilot", "hosts.json")
        copilot_data = self._read_json(copilot_hosts)
        if copilot_data:
            for host, info in copilot_data.items():
                if isinstance(info, dict) and info.get("oauth_token"):
                    return {
                        "source_path": copilot_hosts,
                        "provider": "github",
                        "accessToken": info["oauth_token"],
                        "user": info.get("user"),
                    }

        # 2. gh hosts.yml
        gh_hosts = os.path.join(self.host_home, ".config", "gh", "hosts.yml")
        if os.path.exists(gh_hosts):
            try:
                with open(gh_hosts, "r", encoding="utf-8") as f:
                    content = f.read()
                m_token = re.search(r"oauth_token:\s*([^\s]+)", content)
                m_user = re.search(r"user:\s*([^\s]+)", content)
                if m_token:
                    return {
                        "source_path": gh_hosts,
                        "provider": "github",
                        "accessToken": m_token.group(1),
                        "user": m_user.group(1) if m_user else None,
                    }
            except Exception:
                pass

        return None

    def discover_codex_openai(self) -> Optional[Dict[str, Any]]:
        """Discover credentials from OpenAI and Codex."""
        # 1. Codex auth.json
        codex_auth = os.path.join(self.host_home, ".codex", "auth.json")
        data = self._read_json(codex_auth)
        if data:
            toks = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
            api_key = data.get("OPENAI_API_KEY")
            acc_tok = toks.get("access_token")
            ref_tok = toks.get("refresh_token")
            if api_key or acc_tok:
                return {
                    "source_path": codex_auth,
                    "apiKey": api_key,
                    "accessToken": acc_tok,
                    "refreshToken": ref_tok,
                    "idToken": toks.get("id_token"),
                    "auth_mode": data.get("auth_mode"),
                }

        # 2. config.json or openai credentials
        candidates = [
            os.path.join(self.host_home, ".codex", "config.json"),
            os.path.join(self.host_home, ".openai", "credentials"),
            os.path.join(self.host_home, ".config", "openai", "credentials"),
        ]
        for p in candidates:
            data = self._read_json(p)
            if data:
                return {
                    "source_path": p,
                    "apiKey": data.get("api_key") or data.get("apiKey") or data.get("token"),
                    "accessToken": data.get("access_token"),
                    "refreshToken": data.get("refresh_token"),
                }
        return None

    def discover_kiro(self) -> Optional[Dict[str, Any]]:
        """Discover AWS Kiro credentials."""
        candidates = [
            os.path.join(self.host_home, ".kiro", "credentials"),
            os.path.join(self.host_home, ".kiro", "settings", "auth.json"),
        ]
        for p in candidates:
            data = self._read_json(p)
            if data:
                return {
                    "source_path": p,
                    "accessToken": data.get("accessToken") or data.get("token"),
                    "refreshToken": data.get("refreshToken"),
                    "email": data.get("email"),
                }
        return None

    def discover_codeium(self) -> Optional[Dict[str, Any]]:
        """Discover Codeium and Windsurf configurations and keys."""
        candidates = [
            os.path.join(self.host_home, ".codeium", "config.json"),
            os.path.join(self.host_home, ".windsurf", "auth.json"),
        ]
        for p in candidates:
            data = self._read_json(p)
            if data:
                return {
                    "source_path": p,
                    "apiKey": data.get("apiKey") or data.get("token"),
                }
        return None

    def discover_all(self) -> Dict[str, Any]:
        """Scan all supported providers on the host."""
        return {
            "google": self.discover_google(),
            "claude": self.discover_claude(),
            "github": self.discover_github(),
            "codex": self.discover_codex_openai(),
            "kiro": self.discover_kiro(),
            "codeium": self.discover_codeium(),
        }

    def get_credential_for_provider(self, provider: str) -> Optional[Dict[str, Any]]:
        """Find matching credentials for a gateway provider."""
        p_lower = provider.lower()
        if p_lower in ("antigravity", "gemini-cli", "google"):
            return self.discover_google(p_lower)
        if p_lower in ("claude", "anthropic"):
            return self.discover_claude()
        if p_lower in ("github", "copilot"):
            return self.discover_github()
        if p_lower in ("codex", "openai"):
            return self.discover_codex_openai()
        if p_lower in ("kiro", "aws-kiro"):
            return self.discover_kiro()
        if p_lower in ("codeium", "windsurf"):
            return self.discover_codeium()
        return None
