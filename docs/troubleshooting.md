# Troubleshooting

Start with the message you see in the application or in the server log.

## Sign-in and access

| Symptom | What to check |
| --- | --- |
| No sign-in email | Check junk mail and confirm the address with your administrator. The code-entry page looks the same for every address. Wait a minute before selecting **Send a new code**. |
| **That code did not work.** | Enter the eight letters and digits from the email. A code works once and expires after 15 minutes. Request a new one if it has expired. |
| The app returns to the email form | Request a fresh code in the same browser. The code page needs the pending cookie created when you submitted the email. |
| Sign-in suddenly stops working for an existing manager | Confirm the address is still on the allowlist. Changing the session secret also invalidates existing sessions. |
| **Lockers**, **Certificate copies**, or **Criminal Record Check** is missing | Ask the operator to check the corresponding [feature flag](./configuration.md#environment-variables) and restart the application. |

## Roster and scans

| Symptom | What to check |
| --- | --- |
| `Member ID was not found.` | Compare both IDs on **Staff** with the IDs supplied for verification. Save any corrections, then run a fresh scan from **Overview**. |
| A Red Cross number is rejected | Use digits only and the matching field for the award. Verify the certificate holder's surname and check the **Society Name** stored on **Staff**. |
| **Run scan now** is disabled and the scanner shows offline | Start the [local scanner](./deployment.md#local-scanner). Keep its computer awake and online until **Last scan** says **complete**. |
| **Last scan** reports failure while the grid still shows dates | The grid can keep showing the previous completed scan. Check **Showing results from** and the failure text before using the dates. |
| `Interrupted by a restart.` | Run another scan after the server is back. Deployments can interrupt a scan. |
| Society lookup reports a browser verification challenge | Tell the operator. If the configured Firefox scanner also encounters it, ask the Society for approved automated access and include the challenge time and Ray ID if available. |
| `No completed scan yet.` on a certification download | Run a scan from **Overview** and wait for it to complete. **Lockers** downloads can run before a scan. |

## Reminders

| Symptom | What to check |
| --- | --- |
| **no email on file — will be skipped** | Add the address on **Staff**. |
| A renewal is missing from the schedule | Check the date on **Overview** and run a scan if the renewal comes from the Society or Red Cross. Check any manually entered dates and whether the person is marked **Away**. |
| A reminder is scheduled but there is no delivery | Check **Already sent** first. The operator can then check the scheduler, the configured send hour, and Resend delivery logs. |

## Server startup

| Symptom | What to check |
| --- | --- |
| `Configuration error: SESSION_SECRET is required.` | Generate a secret and pass the intended file with `--env-file .env`. Check for a conflicting exported variable. |
| `BASE_URL must use HTTPS outside explicit local development.` | Use the deployed HTTPS origin, or pair the loopback origin with `DEV_LOG_CODES=true` for local work. |
| `Unable to start Firefox` | Install Firefox through the same Python environment as the app with `python -m playwright install firefox`. On Linux, install browser dependencies with `--with-deps`. |
| The scheduled Monday scan never starts | Check `DISABLE_SCHEDULER`, `SCAN_HOUR`, the server's uptime, and whether the remote scanner is online at the scheduled hour. |

See [Configuration](./configuration.md) for defaults and [Deployment](./deployment.md)
for operational procedures.
