import { entersState, joinVoiceChannel, VoiceConnectionStatus } from '@discordjs/voice';
import '@snazzah/davey';
import { createGateway } from './host-gateway.mjs';

const applicationId = '1577239106864291891';
const guildId = '1493866119700807722';
const channelId = '1577237260888178728';

if (process.argv.includes('--check')) {
  console.log('TAK INT voice dependencies are available.');
} else {
  const token = process.env.DISCORD_TAK_INT_BOT_TOKEN?.trim();
  if (!token) {
    console.error('Set DISCORD_TAK_INT_BOT_TOKEN in the private voice worker environment.');
    process.exit(1);
  }

  let connection;
  let adapter;
  let connected = false;
  let stopping = false;

  function stop(message, code) {
    if (stopping) return;
    stopping = true;
    clearTimeout(joinTimeout);
    if (connection?.state.status !== VoiceConnectionStatus.Destroyed) connection?.destroy();
    gateway.close();
    (code ? console.error : console.log)(message);
    process.exit(code);
  }

  const joinTimeout = setTimeout(() => {
    stop('TAK INT timed out. Check the installation and the View Channel and Connect permissions.', 1);
  }, 60_000);

  const gateway = createGateway({
    token,
    onReady(userId) {
      if (userId !== applicationId) stop('The token belongs to a different Discord bot.', 1);
      if (connection) stop('The Discord gateway reconnected. Restart the TAK INT worker to join again.', 1);
    },
    onDispatch(type, data) {
      if (type === 'GUILD_CREATE' && data.id === guildId && !connection) {
        if (!data.channels?.some(channel => channel.id === channelId && channel.type === 2)) {
          stop('The TAK INT Discord voice channel is unavailable to this bot.', 1);
          return;
        }
        connection = joinVoiceChannel({
          guildId,
          channelId,
          selfMute: true,
          selfDeaf: true,
          daveEncryption: true,
          adapterCreator(methods) {
            adapter = methods;
            return { sendPayload: payload => { gateway.raw(payload); return true; }, destroy() {} };
          },
        });
        connection.on('error', () => stop('The TAK INT voice connection failed.', 1));
        entersState(connection, VoiceConnectionStatus.Ready, 45_000).then(() => {
          clearTimeout(joinTimeout);
          connected = true;
          console.log('Mira Takime Interne joined TAK INT.');
        }).catch(() => stop('Could not connect to TAK INT. Check the voice channel permissions.', 1));
      } else if (type === 'VOICE_SERVER_UPDATE' && data.guild_id === guildId) {
        adapter?.onVoiceServerUpdate(data);
      } else if (type === 'VOICE_STATE_UPDATE' && data.guild_id === guildId && data.user_id === applicationId) {
        if (connected && data.channel_id !== channelId) {
          stop('Mira Takime Interne left TAK INT.', 0);
          return;
        }
        adapter?.onVoiceStateUpdate(data);
      }
    },
    onClose(code) {
      stop(`Discord closed the TAK INT gateway (code ${code}).`, 1);
    },
  });

  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.once(signal, () => stop('Mira Takime Interne stopped.', 0));
  }
}
