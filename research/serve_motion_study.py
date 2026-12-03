"""Serve the phone experiment and store two-device pilot recordings on the LAN."""

import argparse
from datetime import datetime, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import math
from pathlib import Path
import plistlib
import secrets
import ssl
import threading
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PAGE = Path(__file__).resolve().parents[1] / "proof-of-concept.html"
CA_NAME = "Phone Motion Study LAN CA"
MAX_BYTES = 2 * 1024 * 1024
WINDOW_MS = 10_000
OUTCOMES = {
    "completed", "no-readings", "canceled", "hidden", "page-left",
    "permission-denied", "permission-error",
}
TRACE_FIELDS = {
    "schema": "phone-motion-traces-v1",
    "source": "browser-devicemotion",
    "captureDurationMs": WINDOW_MS,
    "prepDurationMs": 3000,
    "acceleration": {"unit": "m/s²", "components": ["x", "y", "z"], "includesGravity": True},
    "rotationRate": {"unit": "deg/s", "components": ["alpha", "beta", "gamma"]},
}


def guid(value):
    return str(UUID(value, version=4)) == value if isinstance(value, str) else False


def number(value):
    return type(value) in (int, float) and abs(value) <= 1e9 and math.isfinite(value)


def vector(value):
    return value is None or (
        isinstance(value, list) and len(value) == 3 and all(number(axis) for axis in value)
    )


def parse_trace(raw):
    trace = json.loads(raw)
    if not isinstance(trace, dict) or any(trace.get(key) != value for key, value in TRACE_FIELDS.items()):
        raise ValueError("Invalid trace header.")
    session = trace.get("sessionId")
    if not guid(session) or not isinstance(trace.get("trials"), list) or len(trace["trials"]) != 1:
        raise ValueError("Expected one trial and a session identifier.")

    trial = trace["trials"][0]
    if not isinstance(trial, dict):
        raise ValueError("Invalid trial.")
    trial_id = trial.get("trialId")
    setup = trial.get("setup")
    samples = trial.get("samples")
    count = trial.get("eventCount")
    outcome = trial.get("outcome")
    condition = trial.get("condition")
    if (
        not guid(trial_id) or not isinstance(setup, str) or not setup.strip() or len(setup) > 120
        or condition not in ("stationary", "shaking")
        or not isinstance(outcome, str) or outcome not in OUTCOMES
        or not isinstance(samples, list) or type(count) is not int or count < len(samples)
        or (outcome == "completed") != bool(samples)
    ):
        raise ValueError("Invalid trial metadata.")

    prior = 0
    for sample in samples:
        if not isinstance(sample, dict) or sample.keys() != {"tMs", "acceleration", "rotationRate"}:
            raise ValueError("Invalid sample.")
        timestamp, acceleration, rotation = sample["tMs"], sample["acceleration"], sample["rotationRate"]
        if (
            not number(timestamp) or not prior <= timestamp < WINDOW_MS
            or not vector(acceleration) or not vector(rotation)
            or (acceleration is None and rotation is None)
        ):
            raise ValueError("Invalid time or sensor vector.")
        prior = timestamp

    clean_trial = {
        "trialId": trial_id, "setup": setup.strip(), "condition": condition,
        "outcome": outcome, "eventCount": count, "samples": samples,
    }
    return {**TRACE_FIELDS, "sessionId": session, "trials": [clean_trial]}


def certificate_name(label):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label)])


def issue_tls(address, state):
    now = datetime.now(timezone.utc)
    root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    root_name = certificate_name(CA_NAME)

    def builder(subject, public_key):
        return (
            x509.CertificateBuilder().subject_name(subject).issuer_name(root_name)
            .public_key(public_key).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=14))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
        )

    root = (
        builder(root_name, root_key.public_key())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .sign(root_key, hashes.SHA256())
    )
    leaf = (
        builder(certificate_name(str(address)), server_key.public_key())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .sign(root_key, hashes.SHA256())
    )
    # Only the address-specific leaf key is retained. The root key is never written to disk.
    (state / "server-key.pem").write_bytes(server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    (state / "server.pem").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (state / "motion-study-ca.crt").write_bytes(root.public_bytes(serialization.Encoding.DER))
    return root


def setup_state(args, address):
    directory = args.state_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    identity = directory / "connection.json"
    if identity.exists():
        config = json.loads(identity.read_text(encoding="utf-8"))
        if config["address"] != str(address) or config["httpsPort"] != args.https_port or config["setupPort"] != args.setup_port:
            raise ValueError("Use a new state directory for a different address or port.")
        certificate = x509.load_der_x509_certificate((directory / "motion-study-ca.crt").read_bytes())
        if datetime.now(timezone.utc) >= certificate.not_valid_after_utc:
            raise ValueError("The study certificate expired. Use a new state directory.")
    else:
        certificate = issue_tls(address, directory)
        config = {
            "address": str(address),
            "httpsPort": args.https_port,
            "setupPort": args.setup_port,
            "studyKey": secrets.token_urlsafe(18),
            "fingerprint": certificate.fingerprint(hashes.SHA256()).hex(":").upper(),
        }
        identity.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    config["setupUrl"] = f"http://{address}:{args.setup_port}/"
    config["studyUrl"] = f"https://{address}:{args.https_port}/study#study={config['studyKey']}"
    return directory, config


def apple_profile(certificate):
    profile_name = "local.phone-motion-study"
    return plistlib.dumps({
        "PayloadType": "Configuration", "PayloadVersion": 1,
        "PayloadIdentifier": profile_name, "PayloadUUID": str(uuid4()),
        "PayloadDisplayName": "Phone Motion Study",
        "PayloadDescription": "Installs the certificate for the local phone motion study.",
        "PayloadContent": [{
            "PayloadType": "com.apple.security.root", "PayloadVersion": 1,
            "PayloadIdentifier": profile_name + ".certificate", "PayloadUUID": str(uuid4()),
            "PayloadDisplayName": CA_NAME, "PayloadCertificateFileName": "motion-study-ca.crt",
            "PayloadContent": certificate,
        }],
    })


class LANServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, lan):
        self.lan = lan
        super().__init__(address, handler)

    def verify_request(self, request, client_address):
        return ipaddress.ip_address(client_address[0]) in self.lan


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def reply(self, body=b"", status=200, mime="text/plain; charset=utf-8", filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "accelerometer=(self), gyroscope=(self)")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        if body:
            self.wfile.write(body)

    def authenticated(self):
        authorization = self.headers.get("Authorization", "").encode("latin-1")
        return secrets.compare_digest(authorization, self.server.authorization)

    def do_GET(self):
        route = urlsplit(self.path).path
        if self.server.setup_page:
            self.send_setup(route)
        elif route in ("/", "/study"):
            self.reply(self.server.page, mime="text/html; charset=utf-8")
        elif route == "/api/study":
            self.reply(status=204 if self.authenticated() else 403)
        else:
            self.reply(status=404)

    def send_setup(self, route):
        if route == "/":
            self.reply(self.server.setup_page, mime="text/html; charset=utf-8")
        elif route == "/motion-study.mobileconfig":
            self.reply(self.server.apple_profile, mime="application/x-apple-aspen-config")
        elif route == "/motion-study-ca.crt":
            self.reply(self.server.certificate, mime="application/x-x509-ca-cert", filename="motion-study-ca.crt")
        else:
            self.reply(status=404)

    def do_POST(self):
        if self.server.setup_page or urlsplit(self.path).path != "/api/trials":
            self.reply(status=404)
            return
        if not self.authenticated():
            self.reply(status=403)
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(status=415)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.reply(status=400)
            return
        if not 0 < length <= MAX_BYTES:
            self.reply(status=413)
            return

        try:
            trace = parse_trace(self.rfile.read(length))
        except (ValueError, OverflowError, TimeoutError):
            self.reply(status=400)
            return

        trial_id = trace["trials"][0]["trialId"]
        path = self.server.data / (trial_id + ".json")
        with self.server.lock:
            if path.exists():
                existing = json.loads(path.read_text(encoding="utf-8"))
                status = 200 if existing["trace"] == trace else 409
            else:
                saved = {
                    "receivedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "trace": trace,
                }
                temporary = path.with_suffix(".tmp")
                temporary.write_text(json.dumps(saved, ensure_ascii=False) + "\n", encoding="utf-8")
                temporary.replace(path)
                status = 201
        self.reply(status=status)


def setup_html(fingerprint):
    return ("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Phone motion study setup</title>
<style>
  body{font:1rem/1.5 system-ui,sans-serif;color:#172f2c;background:#edf4ef;
       max-width:42rem;margin:2rem auto;padding:0 1rem}
  a{color:#175c4c;font-weight:650} code{overflow-wrap:anywhere}
</style>
<h1>Install the study certificate</h1>
<p>Keep both phones on the same local network as the recorder. Compare the SHA-256
fingerprint below with the one shown on the recorder before installing the certificate.</p>
<p><code>""" + escape(fingerprint) + """</code></p>
<h2>iPhone or iPad</h2>
<p>In Safari, <a href="/motion-study.mobileconfig">download the profile</a>. Install
it from Settings → Profile Downloaded. Then open Settings → General → About →
Certificate Trust Settings and enable full trust for Phone Motion Study LAN CA.</p>
<h2>Android</h2>
<p><a href="/motion-study-ca.crt">Download the CA certificate</a>. In Settings,
search for “Install a certificate”, choose “CA certificate”, and select the download.</p>
<p>After installing, open the full HTTPS study link supplied by the recorder.
Use your regular browser and allow motion access when prompted.</p>
</html>""").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--lan", type=ipaddress.IPv4Network, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--https-port", type=int, default=8443)
    parser.add_argument("--setup-port", type=int, default=8080)
    args = parser.parse_args()
    if args.address not in args.lan or not args.address.is_private or not args.lan.is_private:
        parser.error("Use a private IPv4 address and its LAN subnet.")
    directory, config = setup_state(args, args.address)
    data = directory / "data"
    data.mkdir(exist_ok=True)
    certificate = (directory / "motion-study-ca.crt").read_bytes()

    with LANServer((str(args.address), args.setup_port), Handler, args.lan) as setup, \
         LANServer((str(args.address), args.https_port), Handler, args.lan) as study:
        setup.setup_page = setup_html(config["fingerprint"])
        setup.certificate = certificate
        setup.apple_profile = apple_profile(certificate)
        study.setup_page = None
        study.page = PAGE.read_bytes()
        study.data = data
        study.lock = threading.Lock()
        study.authorization = ("Bearer " + config["studyKey"]).encode("ascii")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(directory / "server.pem", directory / "server-key.pem")
        study.socket = tls.wrap_socket(study.socket, server_side=True, do_handshake_on_connect=False)

        thread = threading.Thread(target=setup.serve_forever, daemon=True)
        thread.start()
        print(f"Setup: {config['setupUrl']}\nStudy: {config['studyUrl']}\n"
              f"CA SHA-256: {config['fingerprint']}\nRecordings: {data}", flush=True)
        try:
            study.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            setup.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
