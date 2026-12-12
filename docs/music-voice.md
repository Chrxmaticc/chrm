# voice

The node must run Lavalink **4.2.0 or newer**. Discord now requires end-to-end
encryption (DAVE) in voice, and 4.2.0 is the first node that speaks it. The bot
sends the voice channel id with the voice state, which that version also needs;
`.services` prints the node version and says when it is too old.

In Lavalink v4 the socket only tells us things. Every player change — the voice
state, play, pause, volume, stop — goes over REST to
`/v4/sessions/<id>/players/<guild>`. A client that sends them on the socket gets
nothing at all: the account joins the channel, the chat says now playing, and no
audio comes out.

The account **is** the one streaming, so it cannot hear itself. To check the
sound, listen with a second account (or record the channel). If Discord takes the
account back out of the channel, the bot says so in the channel and names the
voice close code in plain words (kicked, encryption, rate limit).

If other people see a warning icon on the account in the voice channel, the node
did not finish the voice connection. The account is in the channel at Discord,
but no audio can flow. Lavalink then answers the bot with **500** and the words
`Failed to connect to voice server`.

The usual cause is **UDP**. Lavalink opens a UDP socket to the Discord voice
server, and a host that drops UDP cannot finish the join. Render drops UDP, so a
node on Render never plays audio. Railway, Fly.io and a VPS keep it on.

`chrm-lavalink` sets the join timeout to 15 seconds, because the stock 3 is short
for a cold start. That helps a slow host, not a host without UDP.

The bot sends the voice state one more time when this happens. It also does not
send the same voice state twice for a mute change, because that makes the node
rebuild the connection and cut the sound.

One account has one voice session. Do not put the same account in the channel on
a phone as well: the second join takes the voice session, and the other half
drops. Listen from a second account.
