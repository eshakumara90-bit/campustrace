# CampusTrace — College Lost & Found Website

A modern dark-mode college Lost & Found portal built with **Python 3.13**, **SQLite**, and **HTML/CSS/Vanilla JS** — zero external runtime dependencies required.

## Features

- **Dark-Mode Student Hub Feed**: Filter by Lost / Found / Reunited status, keyword search, item category, campus building quick chips, and items held at the Campus Security Desk.
- **Image Uploads**: Drag-and-drop photo uploads for lost/found items and verification proof photos, validated server-side via magic-byte image inspection.
- **Claim & Verification Guard**: Posters set a hidden verification question and private expected answer. Claimants answer the check before contact/handoff details are unlocked.
- **Smart Lost ↔ Found Matching**: Automatically surfaces opposite-type reports matching category, building, or keywords.
- **College Student Accounts & Dashboard**: Registration/login with college email validation (`.edu` / configurable domains) + Student ID, personal dashboard for tracking posts, reviewing incoming claims, and receiving notifications.
- **Campus Security Admin Desk**: Analytics by building and category, moderation queue, claim oversight, Security Desk custody tracking, user role/status controls, live portal settings, and CSV log export.

## Quick Start

Run the server directly with Python 3.13:

```powershell
python campustrace_server.py
```

Then open **http://127.0.0.1:8000** in your browser.

### Optional Flags

- Custom port/host: `python campustrace_server.py --host 127.0.0.1 --port 8080`
- Reset demo database: `python campustrace_server.py --reset-demo`

## Demo Accounts

The login modal includes 1-click demo buttons, or you can sign in manually:

| Role | Email | Password |
| :--- | :--- | :--- |
| Student | `maya.lin@campus.edu` | `Student123!` |
| Student | `jordan.patel@campus.edu` | `Student123!` |
| Campus Security Admin | `security@campus.edu` | `Admin123!` |

## Customizing for Your College

Edit `config.json` (or sign in as Admin and update **Security Desk -> Portal Settings**):

- `college_name`, `college_short_name`, `tagline`
- `security_desk_location`, `security_desk_phone`
- `allowed_email_domains` and `enforce_college_email`
- `require_admin_approval` (moderate new posts before publishing)
- `buildings` and `categories`

## Running Automated Tests

```powershell
python -m unittest discover -s tests -v
```
