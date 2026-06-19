# DeeForce

High-concurrency async scanner for Deezer partner activation short links (`dzr.fm/al/*`).

Deezer distributes activation URLs through carrier and partner campaigns (TIM, Itaú, etc.). Those URLs are often shortened to `https://dzr.fm/al/XXXXXX`. DeeForce brute-forces the short-code space, validates candidates, and saves live activation links to a local file.

```
    ________               ___________                         
    \______ \   ____   ____\_   _____/__________   ____  ____  
    |    |  \_/ __ \_/ __ \|    __)/  _ \_  __ \_/ ___\/ __ \ 
    |    `   \  ___/\  ___/|     \(  <_> )  | \/\  \__\  ___/ 
    /_______  /\___  >\___  >___  / \____/|__|    \___  >___  >
            \/     \/     \/    \/                    \/    \/ 
```

---

## What it does

1. **Generate** random 6-character codes and probe `https://dzr.fm/al/{code}`
2. **Resolve** redirects and extract the partner slug + activation token
3. **Validate** each candidate through HTTP checks and Deezer's internal API
4. **Save** confirmed hits to `valid_links.txt`

A valid hit is a full activation URL, for example:

```
https://www.deezer.com/fr/activate/timbr/validate?token=82b43c951f03d469fc31aebd1f6043b40xxxxxxx
```

---

## How validation works

Deezer activation pages are SPAs. A dead link can still return HTTP 200 on the validate page and only redirect to an error screen in the browser (`SUBSCRIPTION_EXPIRED`, `SUBSCRIPTION_ALREADY_LINKED`, etc.).

DeeForce uses a two-step pipeline:

| Step | What it checks |
|------|----------------|
| **HTTP filter** | Short-link exists, no server-side redirect to `/activate/error`, token + partner slug present |
| **API confirm** | `activate.validateActivationLink` on `gw-light.php` — rejects expired, already-linked, or missing subscriptions |

Only links that pass both steps are saved as hits.

---

## Installation

```bash
git clone https://github.com/kyrazzx/deeforce.git
cd deeforce
pip install -r requirements.txt
```

**Requirements:** Python 3.11+

---

## Usage

```bash
python main.py
```

The scanner runs in batches, printing live results in the terminal with a colored UI ([pystyle](https://pypi.org/project/pystyle/)). Hits are appended to `valid_links.txt`.

| Console output | Meaning |
|----------------|---------|
| `[+] HIT` | Live activation link found and saved |
| `[~] FALSE POS.` | Token found but rejected (expired, already linked, …) |
| `[-] INVALID` | Code does not exist or has no token |

Press `Ctrl+C` to stop.

---

## Configuration

Tuning in `checker.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `CONCURRENT_REQUESTS` | `200` | Links probed per batch |
| `SEMAPHORE_LIMIT` | `80` | Max concurrent HTTP requests |
| `GW_SEMAPHORE_LIMIT` | `8` | Max concurrent Deezer API calls |
| `TIMEOUT` | `8` | Request timeout (seconds) |

Settings in `main.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `BATCHES` | `50` | Number of batches (`0` = run forever) |
| `OUTPUT_FILE` | `valid_links.txt` | Where hits are written |

---

## Disclaimer

This project is provided for educational purposes. Respect Deezer's terms of service and applicable laws. The authors are not responsible for misuse.

---

By [@kyrazzx](https://github.com/kyrazzx)
