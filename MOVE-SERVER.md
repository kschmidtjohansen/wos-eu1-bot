# WOS EU1 – Move the bot to a free Oracle server

This guide moves the bot from Google Cloud to a **free Oracle Cloud server in Europe**. The Oracle server is much bigger
(2 processors and 12 GB memory, against Google's 1 GB). A move script does the technical work: you copy, paste and wait.

**Time:** about an hour, most of it waiting for Oracle. **Cost:** free. **Best on:** a PC or laptop.
**The bot is offline for about 5–10 minutes**, only during step 8. Pick a quiet time for that step.

Everything moves: settings, the database, uploaded pictures and videos, the Google Drive backup login, the website and its
HTTPS certificate (when the website runs on the bot's server), and the website server's link (when it runs elsewhere).
The Google server keeps a full copy until you delete it, so you can always go back.

> ⚠️ **Do the move before Google suspends the account.** A suspended account stops the Google server, and then
> step 6 can't run until the payment details are fixed.

## Step 1 – Create the Oracle account

1. Open <https://www.oracle.com/cloud/free/> and click **Start for free**.
2. Fill in your details. As **Home Region** choose **Germany Central (Frankfurt)** or **Sweden Central (Stockholm)**.
   You can't change it later, and free servers can only be made in the home region.
3. Add a payment card. Oracle uses it to check who you are and doesn't charge for the free servers.
4. Wait for the email that the account is ready (from a few minutes up to a day), then log in at <https://cloud.oracle.com>.

> ✅ You see the Oracle Cloud start page.

## Step 2 – Keep the server from being switched off

Oracle switches off free servers that look "idle" for a week, and a bot uses so little power that it can look idle.
An upgraded account (**Pay As You Go**) is never switched off for that, and the free servers stay free.

1. In the menu (☰) open **Billing & Cost Management → Upgrade and Manage Payment**.
2. Choose **Pay As You Go** and confirm the card. Oracle may put a temporary hold on the card; the bank removes it within a few days.
3. Set an alarm in case anything ever costs money: **Billing & Cost Management → Budgets → Create Budget**.
   Name it *Free check*, amount **1**, alert when actual spending reaches **100 %**, and add your email.

> ✅ The account says *Pay As You Go* and the budget is listed.

## Step 3 – Open Oracle's terminal and make a key

The **Cloud Shell** is a terminal in your browser. You use it to log in to the new server.

1. Click the **`>_`** icon at the top right (**Developer tools → Cloud Shell**) and wait until it's ready.
2. Paste this and press Enter. It makes a login key and shows it:

   ```bash
   [ -f ~/.ssh/id_rsa ] || ssh-keygen -q -t rsa -b 4096 -N '' -f ~/.ssh/id_rsa; cat ~/.ssh/id_rsa.pub
   ```
3. Copy the line it shows (it starts with `ssh-rsa`). You need it in step 4.
   Copy only the command itself, not the little "bash" label above the box.

> ✅ You have a line starting with `ssh-rsa`.

## Step 4 – Create the free server

1. In the menu (☰) open **Compute → Instances → Create instance**. Name it **wos-bot**.
2. **Image:** click **Change image → Ubuntu → Canonical Ubuntu 24.04** (not *Minimal*) → **Select image**.
3. **Shape:** click **Change shape → Ampere → VM.Standard.A1.Flex**. Set **2 OCPUs** and **12 GB memory** → **Select shape**.
   That's the free maximum. Anything above it costs money.
4. **Networking:** keep the defaults (a new network, and *Assign a public IPv4 address* turned on).
5. **Add SSH keys:** choose **Paste public keys** and paste the line from step 3.
6. **Boot volume:** keep the default size. Click **Create**.
7. Wait until the status is **Running** and copy the **Public IP address**.

> 💡 **"Out of capacity"?** Free servers are popular. Pick another **Availability domain** at the top of the form,
> or try again in an hour.

> ✅ The server is *Running* and you have its public IP address.

## Step 5 – Log in to the new server

In the Cloud Shell, paste this (put the new server's IP in place of `NEW_IP`):

```bash
ssh ubuntu@NEW_IP
```

Type **yes** if it asks whether to continue. Then paste this, which fetches the move script:

```bash
git clone -q https://github.com/kschmidtjohansen/wos-eu1-bot.git ~/wosmove
```

> ✅ The prompt says `ubuntu@wos-bot`. Leave this window open.

## Step 6 – Start the move on the Google server

1. In a new browser tab open <https://console.cloud.google.com> → **Compute Engine → VM instances**,
   and click **SSH** next to **wos-bot**. A terminal window opens.
2. Paste these two lines:

   ```bash
   git clone -q https://github.com/kschmidtjohansen/wos-eu1-bot.git ~/wosmove
   sudo bash ~/wosmove/deploy/move.sh start
   ```
3. It shows what will move, including **Website on this server: yes/no**. Note that answer for step 7.
4. It ends with a long line starting with `sudo bash ~/wosmove/deploy/move.sh receive`. **Copy that whole line.**

The bot keeps running on Google until step 8.

> ✅ You copied the `receive` line.

## Step 7 – Prepare the new server

1. **Only if step 6 said "Website on this server: yes":** the website needs ports 80 and 443 opened in Oracle.
   In the menu open **Networking → Virtual cloud networks** → your network → **Security** (or *Security Lists*) →
   **Default Security List** → **Add Ingress Rules**. Source CIDR **`0.0.0.0/0`**, IP protocol **TCP**,
   destination port range **`80,443`** → **Add Ingress Rules**.
2. Go back to the **Cloud Shell** (logged in to the new server) and paste the `receive` line from step 6.
3. It installs what the bot needs (2–4 minutes) and then shows a short line starting with
   `sudo bash ~/wosmove/deploy/move.sh send`. **Copy it.** Leave this window open – it waits for the next step.

> 💡 **The Cloud Shell closed or froze?** The new server carries on by itself. Open the Cloud Shell again, log in
> (step 5's `ssh` line) and run `sudo bash ~/wosmove/deploy/move.sh watch` to follow it.

> ✅ You copied the `send` line, and the Cloud Shell says it's waiting for the package.

## Step 8 – Move the bot

**From here the bot is offline for about 5–10 minutes.**

1. Go to the **Google** SSH window and paste the `send` line.
2. It stops the bot on Google, packs everything and sends it. Then switch to the **Cloud Shell** and watch:
   the new server installs the bot and starts it.
3. It ends with **The bot runs on this server now** and a short list of what's left.

> 💡 **Something went wrong?** Run this in the Google window to start the bot there again, and send Claude the
> last lines from both windows:
> `sudo bash ~/wosmove/deploy/move.sh back`

> ✅ The Cloud Shell says *The bot runs on this server now*, and the bot is online in Discord.

## Step 9 – Point the website to the new server

Do what the Cloud Shell listed under **What's left** – one of these:

- **Your website has its own domain** (for example `bugs.yoursite.com`): where the domain is managed, change its
  **A record** to the new server's IP. Most players reach the new server within an hour.
- **Your website is on another server** (your website server): log in there and run the website setup again, from the
  folder you first installed it from. Give it the new server's IP when it asks:

  ```bash
  sudo bash bugbot/deploy/connect-website.sh
  ```
- **The website was opened by the old server's address** (like `http://8.229.180.109/`): the bot's own links already
  use the new address. Do two things:
  1. In the **Discord Developer Portal** → your bot → **OAuth2 → Redirects**, add the address the Cloud Shell showed
     (it ends in `/api/auth/callback`) and click **Save Changes**. Without it, "Log in with Discord" fails.
  2. Tell staff and players the new address (`http://NEW_IP/staff/` for the staff page) and update bookmarks.

> ✅ The website and the staff page open, and Server status on the staff page is all green.

## Step 10 – Final checks

1. **Discord:** the bot is online. Open a bug report to try it.
2. **Staff page → Server status:** nothing red. If the staff alerts channel says *Manage Webhooks* is missing,
   give the bot that permission in that channel (it's needed for the down alert).
3. **Updates:** nothing changes. When you write **Update bugbot** to Claude, the new server installs it within 5 minutes.
4. **Backups** to Google Drive carry on by themselves.

> ✅ Everything works on the new server.

## Step 11 – Switch off Google

Wait **a few days** with the old server switched off, not deleted, in case you need to go back.

1. **Now:** in Google Cloud → **Compute Engine → VM instances**, tick **wos-bot** → **Stop**.
2. **After a few days**, when all is well: tick **wos-bot** → **Delete** (this also deletes its disk).
   Under **VPC network → IP addresses**, release any address marked *Reserved* or *Static*.
3. You can then ignore Google's payment emails. With nothing left in the project, nothing is charged.
   To close it completely, open **Billing → Account management → Close billing account**.

> ✅ The Google server is deleted and nothing is left that costs money.

<!-- done: 🎉 The bot now runs on its free Oracle server. -->
