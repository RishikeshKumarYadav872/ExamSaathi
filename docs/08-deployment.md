# 8. Deployment

Status: the whole path on this page is tested on GitHub with every push, on a server that starts empty and with a certificate that Caddy signs itself. **The app is not online yet.** A real server, a real domain and a real certificate from Let's Encrypt have not been tried.

## 8.1 What runs on the server

One server runs everything with Docker Compose. It uses the same `docker-compose.yml` as your PC, plus [docker-compose.prod.yml](../docker-compose.prod.yml), which holds only the differences.

```mermaid
flowchart LR
    V[Visitor] -- "HTTPS 443" --> C[Caddy]
    subgraph server [Server]
        C --> F[Page server]
        F --> A[API]
        A --> D[(PostgreSQL)]
        A --> R[(Redis)]
        R --> W[Worker, no internet]
        R --> S[Study worker]
        W --> D
        S --> D
        A --> U[/Uploaded PDFs/]
        W --> U
    end
    A -. "answers" .-> G[Gemini and Tavily]
    S -. "study material" .-> G
```

| Difference to your PC | Why |
|---|---|
| **Caddy** in front, on the ports 80 and 443 | It gets a free HTTPS certificate, renews it, and sends `http://` visitors to `https://`. With Nginx we would have to set this up ourselves |
| No other port is open, not even on the server itself | The database and the API can only be reached by our own containers |
| `ENVIRONMENT=production` | The login cookie works only over HTTPS. The app refuses to start with an example password or an `http://` address |
| Each version has its own image | Going back to the last version needs no new build |
| Containers start again by themselves | Also after the server restarts |
| Limits for memory and log files | One hungry service or one full log must not stop the whole server |

**The visitor's real address.** We count failed logins per address. Behind a proxy, every visitor seems to have the proxy's address, so one person guessing passwords could lock out everybody. The real address now travels from Caddy to the page's server to the API. Each step believes only the step before it: Caddy throws away any address that a visitor made up, the page's server reads it only if `BEHIND_PROXY` is set, and the API's port is closed to everybody else.

**Why not Kubernetes, or a service for each part?** One server is enough for a few hundred students and costs one price. The weak point: if the server breaks, the app is offline until you restore a backup on a new one (8.5).

## 8.2 Where to host it

The app needs about **4 GB of memory**, because the API and both workers load AI models ([measured](#87-memory-and-disk)). Prices from the providers' own pages on 2026-12-29, without tax:

| Option | Memory | Price per month | Good | Bad |
|---|---|---|---|---|
| **Azure for Students** (suggested) | 4 GB, `B2als_v2`, Central India | About $34 with disk and address, paid from **$100 free credit** | No credit card, so it cannot cost you money by surprise. Close to India. You can renew the credit every year while you study | The credit lasts about 3 months without a break. Stop the server when nobody needs it: then only disk and address cost, about $9 |
| DigitalOcean | 4 GB | $24, backups from $4.80 | The simplest to use, fixed price, a data centre in Bangalore | Needs a payment method. We could not confirm on their pages that the old student credit still exists |
| Hetzner | 8 GB, `CX33` | €8.99 | By far the cheapest | Only in Europe, and marked "not available" on that day |
| Oracle Always Free | 12 GB, Arm | $0 | Free without an end date | Often "out of capacity", and Oracle may take back a server that is not busy. It has an Arm processor. We ran the whole server test once on Arm, and it passed |
| Render | 2 GB for each service | $56 to $69 ([details](01-architecture.md#17-running-costs-to-expect)) | No server to look after | The most expensive. The API and the worker cannot share a disk there, so we would first need another file storage |

**Suggestion:** Azure for Students. Put the app online for the weeks when you apply for jobs, and stop the server in between. The same commands work on every Linux server, so you can move later: make a backup, and restore it on the new server.

Sources: [Azure for Students](https://azure.microsoft.com/en-us/free/students/) · [Azure prices](https://prices.azure.com/api/retail/prices) · [DigitalOcean](https://www.digitalocean.com/pricing/droplets) · [Hetzner](https://www.hetzner.com/cloud/cost-optimized) · [Oracle](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) · [Render](https://render.com/pricing)

## 8.3 The first deployment

**1. Create the server.** Ubuntu 24.04, 2 processors, 4 GB of memory, a 64 GB disk, and login with an SSH key instead of a password. In the provider's firewall, open **only** the ports 80 and 443 for everybody, and 22 (SSH) for your own address.

**2. Point an address to it.** Create an `A` record from your domain to the server's IPv4 address, and no `AAAA` record. On Azure you can use the free name of the server instead, such as `examsaathi.centralindia.cloudapp.azure.com`. The [GitHub Student Developer Pack](https://education.github.com/pack) offers a free domain for one year.

**3. Prepare the server.** Log in with SSH. These commands install Docker with [Docker's own script](https://docs.docker.com/engine/install/ubuntu/#install-using-the-convenience-script) and add 4 GB of swap, which is slow extra memory on the disk for the moments when 4 GB are not enough:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
exit
```

Then log in again, so that you may use Docker.

**4. Let the server read the code.** The repository is private, so the server gets its own key that can read this one repository and nothing else:

```bash
ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub
```

Add the line you see on GitHub under **Settings → Deploy keys**, and leave "Allow write access" off. Then:

```bash
git clone git@github.com:RishikeshKumarYadav872/ExamSaathi.git
cd ExamSaathi
```

**5. Create the settings.** This writes `.env` with random secrets. Then add your `GEMINI_API_KEY` in the editor. **Set a spending limit in Google AI Studio first if the key has billing**, because anybody can register:

```bash
deploy/create-env.sh study.example.com
nano .env
```

**6. Start.** The first time takes several minutes, because it builds the images:

```bash
deploy/deploy.sh
```

**7. Check.** Open `https://study.example.com/status`. Create your account, and make it an admin if you want to see the evaluation page:

```bash
docker compose exec api python -m app.make_admin you@example.com
```

## 8.4 Update, and go back

| You want to | Command |
|---|---|
| Put the newest `main` online | `deploy/deploy.sh` |
| Put one certain version online | `deploy/deploy.sh 1a2b3c4` |
| Go back, if the database did not change | The same, with the older version |
| Go back, if the newer version changed the database | `deploy/deploy.sh 1a2b3c4 backups/<time>` |

[deploy.sh](../deploy/deploy.sh) does this:

1. Builds the new images, while the old version keeps running.
2. Makes a backup.
3. Checks that this version can use the database. If not, it stops and nothing has changed.
4. Updates the database with Alembic (the service `migrate`), then replaces the containers. The app is away for about half a minute, because the API loads its models.
5. Waits until everything is ready, and deletes images older than the last three versions.

**Why is a backup needed to go back?** Old code does not know a newer database. Alembic can undo a change, but that would delete what students saved in the new tables. With the backup you know exactly what you get: **everything as it was right before the update**. What students did after it is lost, so go back soon or not at all.

**Database updates by hand** are never needed. To see the current state: `docker compose run --rm migrate alembic current`.

## 8.5 Backups

[backup.sh](../deploy/backup.sh) saves the database and all PDFs in `backups/<time>`, while the app runs. It checks that both can be read again, and keeps the newest 14.

**Every night at 3:00 in India**, with `crontab -e`:

```text
30 21 * * * $HOME/ExamSaathi/deploy/backup.sh >> $HOME/backup.log 2>&1
```

**Copy them to another place.** A backup on the same server is lost together with the server. On your own PC, for example every week:

```powershell
scp -r you@study.example.com:ExamSaathi/backups/2027-01-31T21-30-01Z C:\ExamSaathi-backups\
```

> **Private:** a backup contains every student's PDFs, chats and email addresses. Keep it out of shared folders. A document that a student deletes stays in older backups until those are deleted, too.

**Restore** on the same server:

```bash
deploy/restore.sh backups/2027-01-31T21-30-01Z
```

It first reads the whole backup into a second database next to the current one. Only when that has worked, the two change places. So a broken backup cannot destroy good data.

**If the server is lost:** do steps 1 to 5 of 8.3 on a new server, copy the backup into its `backups` folder, and run:

```bash
deploy/deploy.sh origin/main backups/2027-01-31T21-30-01Z
```

`.env` is not in the backup, because it contains your keys. The new server gets new secrets. Passwords stay the same, but some students have to log in again. You add your Gemini key again.

## 8.6 Is it working? Logs and health

| Question | How to find out |
|---|---|
| Does the app work? | Open `/status`. A free monitoring service can do that every few minutes and send you an email |
| Which part is broken? | `docker compose ps --all`, and look for `unhealthy` or `restarting` |
| What happened? | `docker compose logs --since 1h api worker study-worker` |
| What happened in one request? | Every reply has an `X-Request-ID`. Search it: `docker compose logs api \| grep <id>` |
| Is there enough memory and disk? | `docker stats --no-stream` and `df -h /` |
| Why is there no certificate? | `docker compose logs caddy`. Usually the domain does not point to the server yet, or port 80 is closed |

Logs are one JSON object per line. They never contain questions, answers or text from PDFs. Each service keeps at most 100 MB of logs.

## 8.7 Memory and disk

Measured on GitHub on 2026-12-29:

| Service | Memory after the server test |
|---|---|
| Worker (opens PDFs) | 570 to 720 MB |
| API | 460 to 540 MB |
| Study worker | 220 to 270 MB, and 870 MB after a quality measurement (Phase 13) |
| Page server, PostgreSQL, Redis and Caddy together | About 120 MB |

**Are 4 GB really enough?** We blocked the rest of the memory on a test machine, so that 3.9 GB were left, and ran the whole server test there. It passed. At least 1 GB stayed free, also while the page was built again with the app running. Not included: large PDFs, a quality measurement at the same time, and building every package again. The swap from step 3 of 8.3 is for such moments.

**Disk:** one backend image has 3.35 GB. With the build cache and three versions, plan about 25 GB plus the PDFs and backups. That is why we suggest 64 GB.

## 8.8 Known limits

- **Not online yet.** The real certificate, a real domain, a real firewall and Azure itself have not been tried.
- Only one server. While it is down, the app is down. An update takes the app away for about half a minute.
- Nobody gets an alarm when something breaks or a nightly backup fails. Use a monitoring service for `/status`, and look into `backups` from time to time.
- Backups are not encrypted, and copying them away is your job.
- IPv4 only. Nearly every network can reach that, also mobile networks that use IPv6 themselves.
- Anybody can register. The limits per student are in [Security](05-security.md), but there is no limit for all students together. So a Gemini key with billing needs a spending limit at Google.
