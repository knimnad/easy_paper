"""Local offline license management tool.

Usage examples:
  python scripts/license_manager.py generate-keys
  python scripts/license_manager.py device-id
  python scripts/license_manager.py issue --customer "ABC Institute" --device-id EP-1234-ABCD-5678
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import sys
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

# Ensure repository root is importable when script is run directly.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config import APP_NAME
from services.license_service import LicenseService


def _canonical_payload_bytes(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _write_bytes(path: Path, data: bytes, force: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not force:
        raise FileExistsError(f"File already exists: {path}. Use --force to overwrite.")
    path.write_bytes(data)


def cmd_generate_keys(args: argparse.Namespace) -> int:
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    private_out = Path(args.private_out).resolve()
    public_out = Path(args.public_out).resolve()

    _write_bytes(private_out, private_pem, args.force)
    _write_bytes(public_out, public_pem, args.force)

    print(f"Private key written: {private_out}")
    print(f"Public key written : {public_out}")
    print("Keep the private key secret. Do not commit it to git.")
    return 0


def _load_private_key(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("Private key must be Ed25519.")
    return key


def cmd_issue(args: argparse.Namespace) -> int:
    private_key_path = Path(args.private_key).resolve()
    if not private_key_path.exists():
        raise FileNotFoundError(f"Private key not found: {private_key_path}")

    private_key = _load_private_key(private_key_path)

    issued_at = dt.date.today().isoformat()
    expires_at = args.expires.strip() if args.expires else "lifetime"

    payload = {
        "product": args.product,
        "customer_name": args.customer,
        "device_id": args.device_id.strip().upper(),
        "license_type": "single_device",
        "issued_at": issued_at,
        "expires_at": expires_at,
        "license_id": args.license_id or f"LIC-{uuid.uuid4().hex[:10].upper()}",
        "edition": args.edition,
    }

    if expires_at.lower() not in {"lifetime", "never"}:
        dt.date.fromisoformat(expires_at)

    sig = private_key.sign(_canonical_payload_bytes(payload))
    license_doc = {
        "payload": payload,
        "signature": base64.b64encode(sig).decode("ascii"),
    }

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and not args.force:
        raise FileExistsError(f"Output file exists: {out_path}. Use --force to overwrite.")

    out_path.write_text(json.dumps(license_doc, indent=2), encoding="utf-8")
    print(f"License file created: {out_path}")
    return 0


def cmd_device_id(_: argparse.Namespace) -> int:
    device_id = LicenseService().get_device_id()
    print(device_id)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Easy Paper offline license manager")
    sub = parser.add_subparsers(dest="command", required=True)

    p_keys = sub.add_parser("generate-keys", help="Generate Ed25519 private/public key pair")
    p_keys.add_argument("--private-out", default="license_keys/private_key.pem")
    p_keys.add_argument("--public-out", default="assets/license_public_key.pem")
    p_keys.add_argument("--force", action="store_true", help="Overwrite existing files")
    p_keys.set_defaults(func=cmd_generate_keys)

    p_issue = sub.add_parser("issue", help="Issue a signed one-device license file")
    p_issue.add_argument("--private-key", default="license_keys/private_key.pem")
    p_issue.add_argument("--customer", required=True)
    p_issue.add_argument("--device-id", required=True)
    p_issue.add_argument("--expires", default="lifetime", help="YYYY-MM-DD or lifetime")
    p_issue.add_argument("--license-id", default="")
    p_issue.add_argument("--edition", default="commercial")
    p_issue.add_argument("--product", default=APP_NAME)
    p_issue.add_argument("--out", default="licenses/customer_license.json")
    p_issue.add_argument("--force", action="store_true", help="Overwrite output file")
    p_issue.set_defaults(func=cmd_issue)

    p_dev = sub.add_parser("device-id", help="Print device ID for this machine")
    p_dev.set_defaults(func=cmd_device_id)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
