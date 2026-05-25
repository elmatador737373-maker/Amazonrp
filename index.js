const { Client, GatewayIntentBits, SlashCommandBuilder, REST, Routes, ChannelType, EmbedBuilder } = require('discord.js');
const { OpenAI } = require('openai');
require('dotenv').config();

const client = new Client({ intents: [GatewayIntentBits.Guilds] });
const openai = new OpenAI({ apiKey: process.env.OPENAI_API_KEY });

const commands = [
    new SlashCommandBuilder()
        .setName('creaserver')
        .setDescription('Crea un server avanzato con font speciali, emoji ed embed.')
        .addStringOption(option => 
            option.setName('prompt')
                .setDescription('Tema del server')
                .setRequired(true))
        .addStringOption(option =>
            option.setName('stile')
                .setDescription('Scegli lo stile estetico dei canali')
                .setRequired(false)
                .addChoices(
                    { name: '𝖢𝗒𝖻𝖾𝗋𝗉𝗎𝗇𝗄 / 𝖬𝗈𝖽𝖾𝗋𝗇𝗈', value: 'cyberpunk' },
                    { name: '『 𝖤𝗌𝗍𝖾𝗍𝗂𝖼𝗈 / 𝖦𝖺𝗆𝗂𝗇𝗀 』', value: 'aesthetic' },
                    { name: 'Minimal / Pulito', value: 'minimal' }
                ))
].map(command => command.toJSON());

const rest = new REST({ version: '10' }).setToken(process.env.DISCORD_TOKEN);
(async () => {
    try {
        await rest.put(Routes.applicationCommands(process.env.CLIENT_ID), { body: commands });
        console.log('Comandi avanzati registrati!');
    } catch (error) { console.error(error); }
})();

client.on('interactionCreate', async interaction => {
    if (!interaction.isChatInputCommand()) return;

    if (interaction.commandName === 'creaserver') {
        const promptUtente = interaction.options.getString('prompt');
        const stilescelto = interaction.options.getString('stile') || 'aesthetic';
        
        if (!interaction.member.permissions.has('Administrator')) {
            return interaction.reply({ content: "❌ Permessi insufficienti.", ephemeral: true });
        }

        await interaction.reply(`🔮 **AI all'opera...** Sto progettando un server a tema *"${promptUtente}"* con stile *${stilescelto}*. Attendi...`);

        try {
            const response = await openai.chat.completions.create({
                model: "gpt-4o-mini",
                messages: [
                    { 
                        role: "system", 
                        content: `Sei un Designer professionista di server Discord. Il tuo compito è generare il layout strutturale basandoti sulla richiesta.
                        REGOLE DI COSTRUZIONE ESTETICA:
                        1. Usa SIMBOLI UNICODE e FONT SPECIALI per i nomi (es. ─── ⋆⋅☆⋅⋆ ─── per i divisori, o lettere matematiche come 𝖢𝖧𝖠𝖳, 𝘎𝘈𝘔𝘐𝘕𝘎).
                        2. Ogni canale deve avere un'emoji complessa e coerente all'inizio del nome.
                        3. Se lo stile richiesto è 'cyberpunk', usa simboli geometrici duri (🔋, 🪐, ⚡, 💻, 〢, 🛑). Se è 'aesthetic', usa simboli soft (『』, ☁️, 🪐, 🎧, ⋆). Se è 'minimal', usa uno stile pulito (・ canale).
                        4. Per il canale principale di ogni categoria, scrivi una breve "descrizione_benvenuto" accattivante che il bot invierà come messaggio iniziale.
                        
                        Rispondi ESCLUSIVAMENTE con un JSON strutturato così:
                        {
                          "categories": [
                            {
                              "name": "『 Nome Categoria 』",
                              "channels": [
                                { "name": "💬・chat-generale", "type": "text", "welcome_desc": "Benvenuto nell'hub principale! Qui si parla di tutto." },
                                { "name": "🔊｜𝖫𝗈𝖻𝖻𝗒 𝖵𝗈𝖼𝖺𝗅𝖾", "type": "voice", "welcome_desc": "" }
                              ]
                            }
                          ]
                        }` 
                    },
                    { role: "user", content: `Crea un server a tema: "${promptUtente}". Stile estetico richiesto dei font: ${stilescelto}.` }
                ],
                response_format: { type: "json_object" }
            });

            const strutturaServer = JSON.parse(response.choices[0].message.content);
            const guild = interaction.guild;

            await interaction.editReply("🏗️ Struttura generata dall'IA. Inizio la formattazione dei canali e l'iniezione dei font speciali...");

            for (const categoria of strutturaServer.categories) {
                // Crea Categoria
                const catCreato = await guild.channels.create({
                    name: categoria.name,
                    type: ChannelType.GuildCategory
                });

                for (const canale of categoria.channels) {
                    // Normalizza il nome per i canali testuali (Discord forza il minuscolo e niente spazi per i canali di testo, ma accetta caratteri unicode speciali)
                    let nomeCanale = canale.name;
                    if (canale.type === 'text') {
                        nomeCanale = nomeCanale.toLowerCase().replace(/\s+/g, '-');
                    }

                    // Crea Canale
                    const nuovoCanale = await guild.channels.create({
                        name: nomeCanale,
                        type: canale.type === 'voice' ? ChannelType.GuildVoice : ChannelType.GuildText,
                        parent: catCreato.id
                    });

                    // Se è un canale di testo e ha una descrizione di benvenuto, invia un Embed stilizzato
                    if (canale.type === 'text' && canale.welcome_desc) {
                        const welcomeEmbed = new EmbedBuilder()
                            .setColor('#7289DA')
                            .setTitle(`✨ Benvenuti in ${nuovoCanale.name}!`)
                            .setDescription(canale.welcome_desc)
                            .setTimestamp()
                            .setFooter({ text: 'Generato con Intelligenza Artificiale' });

                        await nuovoCanale.send({ embeds: [welcomeEmbed] });
                    }
                }
            }

            await interaction.followUp("🌟 **Server configurato con successo!** Font speciali applicati, canali divisi e messaggi di benvenuto inviati nei canali principali.");

        } catch (error) {
            console.error(error);
            await interaction.editReply("❌ Errore critico durante la generazione estetica del server.");
        }
    }
});

client.login(process.env.DISCORD_TOKEN);
