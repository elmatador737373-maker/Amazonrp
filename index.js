const { Client, GatewayIntentBits, SlashCommandBuilder, REST, Routes, ChannelType, EmbedBuilder } = require('discord.js');
const { GoogleGenAI, Type } = require('@google/genai');
require('dotenv').config();

const client = new Client({ intents: [GatewayIntentBits.Guilds] });

// Inizializzazione di Gemini con la nuova libreria ufficiale
const ai = new GoogleGenAI({ apiKey: process.env.GEMINI_API_KEY });

const commands = [
    new SlashCommandBuilder()
        .setName('creaserver')
        .setDescription('Crea un server avanzato gratis usando Google Gemini')
        .addStringOption(option => 
            option.setName('prompt')
                .setDescription('Tema del server')
                .setRequired(true))
        .addStringOption(option =>
            option.setName('stile')
                .setDescription('Scegli lo stile estetico dei canali')
                .setRequired(false)
                .addChoices(
                    { name: '𝖢𝗒𝖻𝖾𝗋𝗉𝗎нк / 𝖬𝗈𝖽𝖾𝗋𝗇𝗈', value: 'cyberpunk' },
                    { name: '『 𝖤𝗌𝗍𝖾𝗍𝗂𝖼𝗈 / 𝖦𝖺𝗆𝗂𝗇𝗀 』', value: 'aesthetic' },
                    { name: 'Minimal / Pulito', value: 'minimal' }
                ))
].map(command => command.toJSON());

const rest = new REST({ version: '10' }).setToken(process.env.DISCORD_TOKEN);
(async () => {
    try {
        await rest.put(Routes.applicationCommands(process.env.CLIENT_ID), { body: commands });
        console.log('Comandi per Gemini registrati con successo!');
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

        await interaction.reply(`🔮 **Gemini è all'opera...** Sto progettando un server a tema *"${promptUtente}"* con stile *${stilescelto}*. Attendi qualche secondo...`);

        try {
            // Definiamo rigorosamente lo schema JSON per forzare Gemini a rispondere correttamente
            const schemaStruttura = {
                type: Type.OBJECT,
                properties: {
                    categories: {
                        type: Type.ARRAY,
                        items: {
                            type: Type.OBJECT,
                            properties: {
                                name: { type: Type.STRING },
                                channels: {
                                    type: Type.ARRAY,
                                    items: {
                                        type: Type.OBJECT,
                                        properties: {
                                            name: { type: Type.STRING },
                                            type: { type: Type.STRING }, // 'text' o 'voice'
                                            welcome_desc: { type: Type.STRING }
                                        },
                                        required: ["name", "type", "welcome_desc"]
                                    }
                                }
                            },
                            required: ["name", "channels"]
                        }
                    }
                },
                required: ["categories"]
            };

            // Chiamata ai modelli di testo di Gemini (usiamo gemini-2.5-flash per velocità ed efficienza)
            const response = await ai.models.generateContent({
                model: 'gemini-2.5-flash',
                contents: `Crea la struttura di un server Discord a tema: "${promptUtente}". Stile estetico dei font e delle emoji richiesto: ${stilescelto}.`,
                config: {
                    // Istruzioni di sistema per guidare il comportamento estetico dell'IA
                    systemInstruction: `Sei un Designer professionista di server Discord. Genera strutture organizzate e bellissime.
                    REGOLE ESTETICHE:
                    1. Usa SIMBOLI UNICODE e FONT SPECIALI matematici per i nomi dei canali e delle categorie (es. ─── ⋆⋅☆⋅⋆ ───, 𝖢𝖧𝖠𝖳, 𝘎𝘈𝘔𝘐𝘕𝘎).
                    2. Ogni canale deve avere un'emoji complessa all'inizio del nome coerente con il tema.
                    3. Se lo stile richiesto è 'cyberpunk', usa simboli geometrici duri (🔋, ⚡, 💻, 〢). Se è 'aesthetic', usa simboli soft (『』, ☁️, 🪐, 🎧). Se è 'minimal', usa uno stile molto pulito (es. "・ nome").
                    4. Per ogni canale testuale, fornisci una descrizione di benvenuto accattivante nel campo welcome_desc.`,
                    // Forziamo l'output a essere SOLO il JSON richiesto
                    responseMimeType: 'application/json',
                    responseSchema: schemaStruttura,
                }
            });

            // Gemini restituisce il JSON pulito direttamente nel testo
            const strutturaServer = JSON.parse(response.text);
            const guild = interaction.guild;

            await interaction.editReply("🏗️ Struttura ricevuta da Gemini. Inizio la creazione dei canali avanzati sul server...");

            for (const categoria of strutturaServer.categories) {
                // Crea la Categoria su Discord
                const catCreato = await guild.channels.create({
                    name: categoria.name,
                    type: ChannelType.GuildCategory
                });

                for (const canale of categoria.channels) {
                    let nomeCanale = canale.name;
                    // Discord forza le minuscole e rimuove spazi nei canali di testo standard, ma accetta l'Unicode
                    if (canale.type === 'text') {
                        nomeCanale = nomeCanale.toLowerCase().replace(/\s+/g, '-');
                    }

                    // Crea il Canale (Testo o Voce)
                    const nuovoCanale = await guild.channels.create({
                        name: nomeCanale,
                        type: canale.type === 'voice' ? ChannelType.GuildVoice : ChannelType.GuildText,
                        parent: catCreato.id
                    });

                    // Se è un canale testuale e ha una descrizione, invia il messaggio Embed
                    if (canale.type === 'text' && canale.welcome_desc) {
                        const welcomeEmbed = new EmbedBuilder()
                            .setColor('#34a853') // Verde in onore di Gemini/Google
                            .setTitle(`✨ Benvenuti in ${nuovoCanale.name}!`)
                            .setDescription(canale.welcome_desc)
                            .setTimestamp()
                            .setFooter({ text: 'Struttura generata gratuitamente con Google Gemini 2.5' });

                        await nuovoCanale.send({ embeds: [welcomeEmbed] });
                    }
                }
            }

            await interaction.followUp("🌟 **Server configurato con successo!** Gemini ha applicato font speciali, emoji complesse e messaggi descrittivi.");

        } catch (error) {
            console.error("Errore durante la generazione:", error);
            await interaction.editReply("❌ Si è verificato un errore critico durante la generazione con Gemini.");
        }
    }
});

client.login(process.env.DISCORD_TOKEN);
