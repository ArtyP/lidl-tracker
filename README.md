# Lidl Tracker

Desktop application for Windows that imports your Lidl Plus purchase history and analyzes expenses and price trends.

## Features

- **Import receipts** from your Lidl Plus account via official Lidl web API
- **Browse purchases** with search and time range filtering
- **Spending chart** — monthly/quarterly/yearly spending with stacked discount savings
- **Price trends** — track prices of individual products over time
- **Inflation tracker** — sortable table showing price changes across all products
- **Discount analytics** — see how much you save with discounts (toggle on/off)
- **Product management** — merge duplicate products, split incorrectly grouped items
- **Export to CSV** for further analysis
- **Offline mode** — works without internet after initial sync
- **Dark theme** with multilingual interface (English, German, Russian)

## Installation

### Download installer (recommended)

Download `ReceiptTrackerSetup.exe` from [Releases](../../releases) and run it. No admin rights required.

### Run from source

Requirements: Python 3.11+, Chrome or Edge browser (for first login only).

```bash
git clone https://github.com/ArtyP/lidl-tracker.git
cd lidl-tracker
pip install -r requirements.txt
python main.py
```

## How it works

1. **Log in** with your Lidl Plus Email and password
2. A browser window opens for secure OAuth authentication (first time only)
3. Enter the SMS verification code if prompted
4. Click **Sync** to download your receipts
5. Browse receipts, view spending charts, track price trends

Your data is stored locally in `%APPDATA%\ReceiptTracker\`. No data is sent anywhere except to Lidl's own API.

## Building

### Build executable

```bash
pip install -r requirements.txt
pyinstaller receipt_tracker.spec --noconfirm
```

Output: `dist/ReceiptTracker/`

### Build installer

1. Install [Inno Setup](https://jrsoftware.org/isinfo.php)
2. Build the executable first (see above)
3. Open `installer.iss` in Inno Setup and compile

## Tech stack

- Python 3.11+
- customtkinter — modern GUI
- matplotlib — charts
- SQLite — local database
- Selenium — OAuth login (first time only)
- PyInstaller + Inno Setup — packaging

## Privacy

- All data stays on your machine
- Only communicates with Lidl's official API (`accounts.lidl.com`, `www.lidl.de`)
- Refresh token stored locally in `%APPDATA%\ReceiptTracker\config.json`
- No analytics, no telemetry, no third-party services

## Built with

This project was built entirely using [Claude Code](https://docs.anthropic.com/en/docs/agents-and-tools/claude-code/overview) (Claude Opus 4).

## License

MIT
