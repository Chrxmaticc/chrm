# the node

Two ways to give the bot a Lavalink node, checked in this order:

1. **your own** — set `LAVALINK_URI` and `LAVALINK_PASSWORD` in `.env`, or
   `settings.music.uri` / `settings.music.password` from the dashboard. The host
   must keep UDP: Northflank, Fly.io, a VPS or your own PC. Render drops UDP, so
   voice cannot work there.

   Ours is [chrm-lavalink](https://github.com/Chrxmaticc/chrm-lavalink): a
   Dockerfile, a port and the LavaSrc plugin, ready to deploy. Run it on a host
   that keeps UDP and does not sleep. Northflank Sandbox is free and always on;
   the Fly.io Free plan gives $5 of use a month, and a 512 MB machine is $3.69 of
   it. Railway keeps UDP, but a free service sleeps after 5 to 10 minutes, so the
   music stops; use it for a test only. Then put the node URL here as
   `LAVALINK_URI` and the password as `LAVALINK_PASSWORD`. It searches soundcloud
   by default, has deezer ready for when you add an `arl`, and has no youtube.

   No card and no host? Run the node on your own PC and put a free Cloudflare
   quick tunnel in front of it: `cloudflared tunnel --url http://127.0.0.1:10000`
   prints an `https://<words>.trycloudflare.com` URL. It needs no account. The
   URL changes on every start, and the PC must stay on. Steps:
   [docs/own-pc.md](https://github.com/Chrxmaticc/chrm-lavalink/blob/main/docs/own-pc.md).

   Ports: an https node is on **443**, a plain node is on **2333**. A URL with no
   port gets the right one by itself. `https://node.example` uses 443, and
   `http://node.example` or just `node.example` uses 2333.

   Your own node needs the soundy jar in `plugins/` (soundcloud) and LavaSrc for
   deezer. Soundy is not on maven, so it does not go in the list below:

   ```yaml
   lavalink:
     plugins:
       - dependency: "com.github.topi314.lavasrc:lavasrc-plugin:4.8.3"
         repository: "https://maven.lavalink.dev/releases"
     server:
       sources:
         soundcloud: false
   plugins:
     soundy:
       enabled: true
     lavasrc:
       providers:
         - "dzsearch:%QUERY%"
       sources:
         deezer: true
       deezer:
         arl: "your deezer arl cookie"
         masterDecryptionKey: "your deezer master decryption key"
   ```

   Those two deezer values are the reason deezer cannot be a zero-config
   source: the arl comes from a logged-in deezer browser session, through its
   devtools, and the master key is `g4el58wc0zvf9na1`. Keep both on the node, not
   in this repo.
2. **ours** — with neither set and `java` on the host, the plugin downloads
   `Lavalink.jar` and the soundy jar into `lavalink/`, writes an `application.yml`
   with a generated password and the LavaSrc plugin, and runs it on a free local
   port. A source whose keys are missing stays off, and the console says which
   env var it wants. `MUSIC_LOCAL_NODE=0` turns that off. That folder holds a
   ~50 MB jar, the generated password and the node log, so do not commit it.
