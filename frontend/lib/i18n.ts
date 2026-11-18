/**
 * Fixed text for the scan page and the site report, in English, Spanish and French.
 *
 * Everything is in this file, so it works offline: no translation service is called.
 * The detailed reason and "Next:" text come from data/context/bands.csv in English and
 * are not translated here; the page says "Details in English" next to them.
 */
import { useMemo } from "react";
import { create } from "zustand";

export const LANGUAGES = [
  { code: "en", name: "English", english: "English" },
  { code: "es", name: "Español", english: "Spanish" },
  { code: "fr", name: "Français", english: "French" },
] as const;

export type Language = (typeof LANGUAGES)[number]["code"];

const EN = {
  "language.choose": "Language",
  "app.local": "Running locally",

  "scan.title": "Scan the area",
  "scan.scanning": "Scanning",
  "scan.listening": "Listening…",
  "scan.thinking": "Making sense of it…",
  "scan.intro":
    "Argus listens to the airwaves and tells you what is normal here, what is not, and what to check next.",
  "scan.listeningAt": "Listening from 88 MHz to 6 GHz at {site}.",
  "scan.thisSite": "this site",
  "scan.found": "Found {n} signals. Checking what each one is and whether it belongs here.",
  "scan.start": "Start scan",
  "scan.again": "Scan again",
  "scan.seeLast": "See last result",
  "scan.spectrum": "Spectrum from 88 MHz to 6 GHz",
  "scan.spectrumFound": "Spectrum from 88 MHz to 6 GHz, {n} signals found so far",
  "scan.heard": "Heard so far",
  "scan.more": "+{n} more",
  "scan.demoBadge": "Demo mode: sample campus signals, not a live radio",
  "scan.andrewBadge": "Demo: illustrative scenario by Andrew, not a real capture",

  "scene.choose": "Scenario",
  "scene.campus": "Campus sample",
  "scene.normal": "Normal day",
  "scene.drone": "Drone nearby",
  "scene.jamming": "Jamming",

  "verdict.jamming": "Possible jamming",

  "tier.well_tested": "Well tested",
  "tier.limited": "Limited testing",
  "tier.not_tested": "Not tested",
  "health.pickRadio": "Which radio?",
  "health.rate": "{rate} MS/s",
  "health.width": "Usual width: {width}",
  "health.unavailable": "Model health is not available. Run python scripts/build_reliability.py.",
  "health.licenceWarning": "Training data not licensed for sharing; being replaced.",
  "radio.supported": "Works",
  "radio.partial": "Partly",
  "radio.not_supported": "Doesn't work",

  "demo.badge": "Demo data",
  "demo.tipCampus": "{scene}: sample campus signals",
  "demo.tipAndrew": "{scene}: illustrative scenario by Andrew, not a real capture",
  "demo.controls": "Demo controls",
  "demo.shortcut": "Shortcut: Shift+D",
  "demo.close": "Close",

  "likely.wifi": "Looks like Wi-Fi or Bluetooth",
  "likely.drone": "Possible drone",
  "likely.gps": "Something on GPS",
  "likely.aircraft": "Looks like aircraft radio",
  "likely.radar": "Looks like radar",
  "likely.phone": "Looks like a phone network",
  "likely.sensor": "Looks like a sensor or remote",
  "likely.station": "Looks like a radio station",
  "likely.ham": "Looks like ham radio",
  "likely.restricted": "On the restricted list",
  "likely.mystery": "Mystery signal",
  "likely.signal": "Signal",

  "group.needs_review": "Needs a closer look",
  "group.unknown": "Unknown",
  "group.expected": "Normal here",

  "verdict.review.one": "{n} signal needs a closer look",
  "verdict.review.other": "{n} signals need a closer look",
  "explain.review.one":
    "Most of what we heard is normal for {site}, but {n} signal does not belong here. Tap the red tiles below to see them.",
  "explain.review.other":
    "Most of what we heard is normal for {site}, but {n} signals do not belong here. Tap the red tiles below to see them.",
  "verdict.unknown": "Mostly normal",
  "explain.unknown.one": "Nothing alarming. We could not place {n} signal.",
  "explain.unknown.other": "Nothing alarming. We could not place {n} signals.",
  "verdict.normal": "Normal activity",
  "explain.normal": "Everything we heard is what we would expect at {site}.",

  "report.label": "Site report",
  "report.inAir": "What's in the air",
  "report.worst": ", worst: {group}",
  "report.hint": "Tap a tile to see the signals behind it.",
  "report.hintRed": "Tap a tile to see the signals behind it. Start with the red ones.",
  "report.safety": "Safety band: listen only",
  "report.signal": "signal {id}",
  "report.next": "Next: ",
  "report.showMore": "Show {n} more",
  "report.detailsInEnglish": "Details in English",
  "report.ask": "Ask about any of the {n} signals, or start with a question below.",

  "location.at": "Location: {site} ({lat}, {lon}) · from site profile",
  "location.atNoCoords": "Location: {site} · from site profile",
  "location.gpsWarning": "Location may be unreliable: GPS interference detected nearby.",

  "packet.export": "Package for HQ",
  "packet.exporting": "Packaging…",
  "packet.ready": "Packet ready: {n} signals, {size} KB",
  "packet.fingerprint": "Fingerprint {fp}",
  "packet.failed": "The packet could not be made in this browser.",
  "packet.open": "Open a packet",
  "packet.openedFrom": "Opened from packet {fp}, created {time} at {site}",
  "packet.viewOnly": "View only. The chat still answers about this computer's own scan.",
  "packet.close": "Close packet",
  "packet.changed": "This packet was changed after it was created",
  "packet.invalid": "This file is not an Argus packet.",

  "data.open": "Data view",
  "data.back": "Back to scan",
  "data.title": "Data",
  "data.airView": "Air View",
  "data.airViewExplain": "What the last scan heard here, and what to keep an eye on.",
  "data.empty": "Run a scan to see what's in the air here.",
  "data.verdict": "Verdict",
  "data.counts": "Signal counts",
  "data.countsExplain": "How many signals landed in each group, out of {n}.",
  "data.signals": "Signals found",
  "data.signalsExplain": "Every signal from the scan, worst first. Tap one to see why and what to check next.",
  "data.noBand": "No band on our list",
  "data.bands": "Bands to watch here",
  "data.bandsExplain": "From the band table and this site's profile, most urgent first.",
  "data.bandsLoading": "Loading the band list…",
  "data.bandsUnavailable": "The band list is not available. Is the Laya service running?",
  "data.normal": "What's making the normal signal",
  "data.normalExplain": "Signals that are normal here, grouped by what they probably are.",
  "data.noNormal": "Nothing in this scan was normal for this site.",
  "data.backend": "Backend View",
  "backend.advanced": "Advanced",
  "backend.explain": "How far to trust Argus's signal classifier, and on which radios.",
  "backend.loading": "Loading…",
  "backend.headline": "Headline test accuracy: {pct}",
  "backend.overstates": "This overstates field performance: several signals are tested on only 1-3 recordings, and most bands contain one signal type.",
  "backend.table": "Reliability by signal",
  "backend.tableExplain": "One row per signal type. Tap a signal for each model's score and where its data came from; tap a radio for the reason.",
  "col.signal": "Signal",
  "col.reliability": "Reliability",
  "col.tests": "Test recordings",
  "col.best": "Best score",
  "col.confused": "Most often confused with",
  "col.trained": "Trained on radios at",
  "col.works": "Works on",
  "backend.none": "None",
  "backend.scores": "Score per model",
  "backend.routed": "used for this signal",
  "backend.notScored": "not scored",
  "backend.datasets": "Datasets",
  "backend.dataKind": "Data",
  "backend.trainingWindows": "Training windows",
  "backend.licence": "Licence",
  "kind.real": "Real",
  "kind.simulated": "Simulated",
  "kind.both": "Real and simulated",
  "backend.radios": "Radio compatibility",
  "backend.radiosExplain": "Pick a radio to see which signals it can capture and classify.",
  "backend.sources": "Data sources",
  "backend.sourcesExplain": "Where the recordings came from, and under what licence.",
  "backend.usedFor": "Used for: {classes}",
  "backend.licenceIssue": "Licence question",
  "backend.issues": "Known issues and fixes",
  "backend.issuesExplain": "Problems found in the data, and what we are doing about them. Source: {source}.",
  "backend.fix": "Fix: ",
  "issue.open": "Open",
  "issue.in_progress": "In progress",
  "issue.fixed": "Fixed",
  "backend.run": "Model run {run}, {date}",
  "backend.csv": "Download table (CSV)",
  "backend.json": "Download full report (JSON)",
  "radioShort.hackrf_one": "HackRF",
  "radioShort.rtl_sdr": "RadioHound",
  "radioShort.usrp_b205mini": "B205mini",
  "watch.restricted": "Restricted here",
  "watch.any_signal": "Any signal",
  "watch.drone": "Drone link",
  "watch.safety": "Safety band",
} as const;

export type MessageKey = keyof typeof EN;
type Messages = Record<MessageKey, string>;

const ES: Messages = {
  "language.choose": "Idioma",
  "app.local": "Funcionando en este equipo",

  "scan.title": "Explorar la zona",
  "scan.scanning": "Escaneando",
  "scan.listening": "Escuchando…",
  "scan.thinking": "Interpretando lo escuchado…",
  "scan.intro":
    "Argus escucha las ondas y te dice qué es normal aquí, qué no lo es y qué revisar después.",
  "scan.listeningAt": "Escuchando de 88 MHz a 6 GHz en {site}.",
  "scan.thisSite": "este lugar",
  "scan.found": "Se encontraron {n} señales. Comprobando qué es cada una y si es normal aquí.",
  "scan.start": "Iniciar escaneo",
  "scan.again": "Escanear de nuevo",
  "scan.seeLast": "Ver el último resultado",
  "scan.spectrum": "Espectro de 88 MHz a 6 GHz",
  "scan.spectrumFound": "Espectro de 88 MHz a 6 GHz, {n} señales encontradas hasta ahora",
  "scan.heard": "Escuchado hasta ahora",
  "scan.more": "+{n} más",
  "scan.demoBadge": "Modo demo: señales de muestra del campus, no es una radio en vivo",
  "scan.andrewBadge": "Demo: escenario ilustrativo de Andrew, no es una captura real",

  "scene.choose": "Escenario",
  "scene.campus": "Muestra del campus",
  "scene.normal": "Día normal",
  "scene.drone": "Dron cerca",
  "scene.jamming": "Bloqueo de señal",

  "verdict.jamming": "Posible bloqueo de señal",

  "tier.well_tested": "Bien probado",
  "tier.limited": "Pruebas limitadas",
  "tier.not_tested": "Sin probar",
  "health.pickRadio": "¿Qué radio?",
  "health.rate": "{rate} MS/s",
  "health.width": "Ancho habitual: {width}",
  "health.unavailable": "El estado del modelo no está disponible. Ejecuta python scripts/build_reliability.py.",
  "health.licenceWarning": "Datos de entrenamiento sin licencia para compartir; se están reemplazando.",
  "radio.supported": "Funciona",
  "radio.partial": "En parte",
  "radio.not_supported": "No funciona",

  "demo.badge": "Datos de demostración",
  "demo.tipCampus": "{scene}: señales de muestra del campus",
  "demo.tipAndrew": "{scene}: escenario ilustrativo de Andrew, no es una captura real",
  "demo.controls": "Controles de demostración",
  "demo.shortcut": "Atajo: Mayús+D",
  "demo.close": "Cerrar",

  "likely.wifi": "Parece Wi-Fi o Bluetooth",
  "likely.drone": "Posible dron",
  "likely.gps": "Algo en la banda GPS",
  "likely.aircraft": "Parece radio de aviación",
  "likely.radar": "Parece un radar",
  "likely.phone": "Parece una red de telefonía",
  "likely.sensor": "Parece un sensor o un control remoto",
  "likely.station": "Parece una emisora de radio",
  "likely.ham": "Parece radioaficionado",
  "likely.restricted": "En la lista restringida",
  "likely.mystery": "Señal misteriosa",
  "likely.signal": "Señal",

  "group.needs_review": "Requiere revisión",
  "group.unknown": "Desconocida",
  "group.expected": "Normal aquí",

  "verdict.review.one": "{n} señal requiere revisión",
  "verdict.review.other": "{n} señales requieren revisión",
  "explain.review.one":
    "Casi todo lo que escuchamos es normal en {site}, pero {n} señal no encaja aquí. Toca las fichas rojas de abajo para verla.",
  "explain.review.other":
    "Casi todo lo que escuchamos es normal en {site}, pero {n} señales no encajan aquí. Toca las fichas rojas de abajo para verlas.",
  "verdict.unknown": "Casi todo normal",
  "explain.unknown.one": "Nada alarmante. No pudimos identificar {n} señal.",
  "explain.unknown.other": "Nada alarmante. No pudimos identificar {n} señales.",
  "verdict.normal": "Actividad normal",
  "explain.normal": "Todo lo que escuchamos es lo esperable en {site}.",

  "report.label": "Informe del lugar",
  "report.inAir": "Qué hay en el aire",
  "report.worst": ", la más grave: {group}",
  "report.hint": "Toca una ficha para ver sus señales.",
  "report.hintRed": "Toca una ficha para ver sus señales. Empieza por las rojas.",
  "report.safety": "Banda de seguridad: solo escuchar",
  "report.signal": "señal {id}",
  "report.next": "Siguiente paso: ",
  "report.showMore": "Mostrar {n} más",
  "report.detailsInEnglish": "Detalles en inglés",
  "report.ask": "Pregunta por cualquiera de las {n} señales o empieza con una pregunta de abajo.",

  "location.at": "Ubicación: {site} ({lat}, {lon}) · según el perfil del lugar",
  "location.atNoCoords": "Ubicación: {site} · según el perfil del lugar",
  "location.gpsWarning": "La ubicación puede no ser fiable: se detectó interferencia GPS cerca.",

  "packet.export": "Empaquetar para la sede",
  "packet.exporting": "Empaquetando…",
  "packet.ready": "Paquete listo: {n} señales, {size} KB",
  "packet.fingerprint": "Huella {fp}",
  "packet.failed": "No se pudo crear el paquete en este navegador.",
  "packet.open": "Abrir un paquete",
  "packet.openedFrom": "Abierto desde el paquete {fp}, creado el {time} en {site}",
  "packet.viewOnly": "Solo lectura. El chat sigue respondiendo sobre el escaneo de este equipo.",
  "packet.close": "Cerrar paquete",
  "packet.changed": "Este paquete se modificó después de crearse",
  "packet.invalid": "Este archivo no es un paquete de Argus.",

  "data.open": "Vista de datos",
  "data.back": "Volver al escaneo",
  "data.title": "Datos",
  "data.airView": "Vista del aire",
  "data.airViewExplain": "Lo que oyó el último escaneo aquí y qué conviene vigilar.",
  "data.empty": "Haz un escaneo para ver qué hay en el aire aquí.",
  "data.verdict": "Veredicto",
  "data.counts": "Recuento de señales",
  "data.countsExplain": "Cuántas señales quedaron en cada grupo, de {n}.",
  "data.signals": "Señales encontradas",
  "data.signalsExplain": "Todas las señales del escaneo, las peores primero. Toca una para ver por qué y qué revisar.",
  "data.noBand": "Ninguna banda de nuestra lista",
  "data.bands": "Bandas a vigilar aquí",
  "data.bandsExplain": "De la tabla de bandas y el perfil de este sitio, las más urgentes primero.",
  "data.bandsLoading": "Cargando la lista de bandas…",
  "data.bandsUnavailable": "La lista de bandas no está disponible. ¿Está en marcha el servicio de Laya?",
  "data.normal": "Qué produce la señal normal",
  "data.normalExplain": "Señales normales aquí, agrupadas por lo que probablemente son.",
  "data.noNormal": "Nada en este escaneo era normal para este sitio.",
  "data.backend": "Vista del sistema",
  "backend.advanced": "Avanzado",
  "backend.explain": "Cuánto fiarse del clasificador de señales de Argus, y con qué radios.",
  "backend.loading": "Cargando…",
  "backend.headline": "Precisión principal en prueba: {pct}",
  "backend.overstates": "Esto exagera el rendimiento en campo: varias señales se prueban con solo 1-3 grabaciones, y la mayoría de las bandas contienen un solo tipo de señal.",
  "backend.table": "Fiabilidad por señal",
  "backend.tableExplain": "Una fila por tipo de señal. Toca una señal para ver la puntuación de cada modelo y de dónde salieron sus datos; toca una radio para ver el motivo.",
  "col.signal": "Señal",
  "col.reliability": "Fiabilidad",
  "col.tests": "Grabaciones de prueba",
  "col.best": "Mejor puntuación",
  "col.confused": "Se confunde más con",
  "col.trained": "Entrenado con radios a",
  "col.works": "Funciona en",
  "backend.none": "Ninguna",
  "backend.scores": "Puntuación por modelo",
  "backend.routed": "usado para esta señal",
  "backend.notScored": "sin puntuar",
  "backend.datasets": "Conjuntos de datos",
  "backend.dataKind": "Datos",
  "backend.trainingWindows": "Ventanas de entrenamiento",
  "backend.licence": "Licencia",
  "kind.real": "Reales",
  "kind.simulated": "Simulados",
  "kind.both": "Reales y simulados",
  "backend.radios": "Compatibilidad de radios",
  "backend.radiosExplain": "Elige una radio para ver qué señales puede captar y clasificar.",
  "backend.sources": "Fuentes de datos",
  "backend.sourcesExplain": "De dónde salieron las grabaciones y con qué licencia.",
  "backend.usedFor": "Usado para: {classes}",
  "backend.licenceIssue": "Consulta de licencia",
  "backend.issues": "Problemas conocidos y soluciones",
  "backend.issuesExplain": "Problemas encontrados en los datos y qué hacemos al respecto. Fuente: {source}.",
  "backend.fix": "Solución: ",
  "issue.open": "Abierto",
  "issue.in_progress": "En curso",
  "issue.fixed": "Resuelto",
  "backend.run": "Ejecución del modelo {run}, {date}",
  "backend.csv": "Descargar tabla (CSV)",
  "backend.json": "Descargar informe completo (JSON)",
  "radioShort.hackrf_one": "HackRF",
  "radioShort.rtl_sdr": "RadioHound",
  "radioShort.usrp_b205mini": "B205mini",
  "watch.restricted": "Restringida aquí",
  "watch.any_signal": "Cualquier señal",
  "watch.drone": "Enlace de dron",
  "watch.safety": "Banda de seguridad",
};

const FR: Messages = {
  "language.choose": "Langue",
  "app.local": "Fonctionne en local",

  "scan.title": "Analyser la zone",
  "scan.scanning": "Analyse en cours",
  "scan.listening": "Écoute…",
  "scan.thinking": "Interprétation…",
  "scan.intro":
    "Argus écoute les ondes et vous dit ce qui est normal ici, ce qui ne l'est pas et quoi vérifier ensuite.",
  "scan.listeningAt": "Écoute de 88 MHz à 6 GHz : {site}.",
  "scan.thisSite": "ce site",
  "scan.found": "{n} signaux trouvés. Vérification de ce que chacun est et s'il a sa place ici.",
  "scan.start": "Lancer l'analyse",
  "scan.again": "Relancer l'analyse",
  "scan.seeLast": "Voir le dernier résultat",
  "scan.spectrum": "Spectre de 88 MHz à 6 GHz",
  "scan.spectrumFound": "Spectre de 88 MHz à 6 GHz, {n} signaux trouvés jusqu'ici",
  "scan.heard": "Entendu jusqu'ici",
  "scan.more": "+{n} autres",
  "scan.demoBadge": "Mode démo : signaux d'exemple du campus, pas une radio en direct",
  "scan.andrewBadge": "Démo : scénario illustratif d'Andrew, pas une capture réelle",

  "scene.choose": "Scénario",
  "scene.campus": "Échantillon du campus",
  "scene.normal": "Journée normale",
  "scene.drone": "Drone à proximité",
  "scene.jamming": "Brouillage",

  "verdict.jamming": "Brouillage possible",

  "tier.well_tested": "Bien testé",
  "tier.limited": "Tests limités",
  "tier.not_tested": "Non testé",
  "health.pickRadio": "Quelle radio ?",
  "health.rate": "{rate} MS/s",
  "health.width": "Largeur habituelle : {width}",
  "health.unavailable": "L'état du modèle n'est pas disponible. Lancez python scripts/build_reliability.py.",
  "health.licenceWarning": "Données d'entraînement sans licence de partage ; en cours de remplacement.",
  "radio.supported": "Fonctionne",
  "radio.partial": "En partie",
  "radio.not_supported": "Ne fonctionne pas",

  "demo.badge": "Données de démo",
  "demo.tipCampus": "{scene} : signaux d'exemple du campus",
  "demo.tipAndrew": "{scene} : scénario illustratif d'Andrew, pas une capture réelle",
  "demo.controls": "Commandes de démo",
  "demo.shortcut": "Raccourci : Maj+D",
  "demo.close": "Fermer",

  "likely.wifi": "Ressemble à du Wi-Fi ou Bluetooth",
  "likely.drone": "Drone possible",
  "likely.gps": "Quelque chose sur le GPS",
  "likely.aircraft": "Ressemble à une radio d'avion",
  "likely.radar": "Ressemble à un radar",
  "likely.phone": "Ressemble à un réseau mobile",
  "likely.sensor": "Ressemble à un capteur ou une télécommande",
  "likely.station": "Ressemble à une station de radio",
  "likely.ham": "Ressemble à un radioamateur",
  "likely.restricted": "Sur la liste restreinte",
  "likely.mystery": "Signal mystère",
  "likely.signal": "Signal",

  "group.needs_review": "À examiner de plus près",
  "group.unknown": "Inconnu",
  "group.expected": "Normal ici",

  "verdict.review.one": "{n} signal à examiner de plus près",
  "verdict.review.other": "{n} signaux à examiner de plus près",
  "explain.review.one":
    "La plupart de ce que nous avons entendu est normal pour {site}, mais {n} signal n'a pas sa place ici. Touchez les cases rouges ci-dessous pour le voir.",
  "explain.review.other":
    "La plupart de ce que nous avons entendu est normal pour {site}, mais {n} signaux n'ont pas leur place ici. Touchez les cases rouges ci-dessous pour les voir.",
  "verdict.unknown": "Plutôt normal",
  "explain.unknown.one": "Rien d'alarmant. Nous n'avons pas pu identifier {n} signal.",
  "explain.unknown.other": "Rien d'alarmant. Nous n'avons pas pu identifier {n} signaux.",
  "verdict.normal": "Activité normale",
  "explain.normal": "Tout ce que nous avons entendu est normal pour {site}.",

  "report.label": "Rapport du site",
  "report.inAir": "Ce qu'il y a dans l'air",
  "report.worst": ", le plus grave : {group}",
  "report.hint": "Touchez une case pour voir ses signaux.",
  "report.hintRed": "Touchez une case pour voir ses signaux. Commencez par les rouges.",
  "report.safety": "Bande de sécurité : écoute seulement",
  "report.signal": "signal {id}",
  "report.next": "Étape suivante : ",
  "report.showMore": "Afficher {n} de plus",
  "report.detailsInEnglish": "Détails en anglais",
  "report.ask": "Posez une question sur l'un des {n} signaux, ou commencez par une question ci-dessous.",

  "location.at": "Position : {site} ({lat}, {lon}) · d'après le profil du site",
  "location.atNoCoords": "Position : {site} · d'après le profil du site",
  "location.gpsWarning": "La position peut être peu fiable : interférence GPS détectée à proximité.",

  "packet.export": "Préparer un paquet pour le QG",
  "packet.exporting": "Préparation…",
  "packet.ready": "Paquet prêt : {n} signaux, {size} Ko",
  "packet.fingerprint": "Empreinte {fp}",
  "packet.failed": "Impossible de créer le paquet dans ce navigateur.",
  "packet.open": "Ouvrir un paquet",
  "packet.openedFrom": "Ouvert depuis le paquet {fp}, créé le {time} à {site}",
  "packet.viewOnly": "Lecture seule. Le chat répond toujours sur l'analyse de cet ordinateur.",
  "packet.close": "Fermer le paquet",
  "packet.changed": "Ce paquet a été modifié après sa création",
  "packet.invalid": "Ce fichier n'est pas un paquet Argus.",

  "data.open": "Vue des données",
  "data.back": "Retour au scan",
  "data.title": "Données",
  "data.airView": "Vue des ondes",
  "data.airViewExplain": "Ce que le dernier scan a capté ici, et ce qu'il faut surveiller.",
  "data.empty": "Lancez un scan pour voir ce qu'il y a dans les ondes ici.",
  "data.verdict": "Verdict",
  "data.counts": "Nombre de signaux",
  "data.countsExplain": "Combien de signaux dans chaque groupe, sur {n}.",
  "data.signals": "Signaux trouvés",
  "data.signalsExplain": "Tous les signaux du scan, les pires d'abord. Touchez-en un pour voir pourquoi et quoi vérifier.",
  "data.noBand": "Aucune bande de notre liste",
  "data.bands": "Bandes à surveiller ici",
  "data.bandsExplain": "D'après la table des bandes et le profil de ce site, les plus urgentes d'abord.",
  "data.bandsLoading": "Chargement de la liste des bandes…",
  "data.bandsUnavailable": "La liste des bandes n'est pas disponible. Le service Laya est-il lancé ?",
  "data.normal": "D'où vient le signal normal",
  "data.normalExplain": "Les signaux normaux ici, regroupés par ce qu'ils sont probablement.",
  "data.noNormal": "Rien dans ce scan n'était normal pour ce site.",
  "data.backend": "Vue du système",
  "backend.advanced": "Avancé",
  "backend.explain": "Jusqu'où faire confiance au classifieur de signaux d'Argus, et avec quelles radios.",
  "backend.loading": "Chargement…",
  "backend.headline": "Précision principale en test : {pct}",
  "backend.overstates": "Cela surestime les performances sur le terrain : plusieurs signaux ne sont testés que sur 1 à 3 enregistrements, et la plupart des bandes ne contiennent qu'un type de signal.",
  "backend.table": "Fiabilité par signal",
  "backend.tableExplain": "Une ligne par type de signal. Touchez un signal pour le score de chaque modèle et l'origine de ses données ; touchez une radio pour la raison.",
  "col.signal": "Signal",
  "col.reliability": "Fiabilité",
  "col.tests": "Enregistrements de test",
  "col.best": "Meilleur score",
  "col.confused": "Le plus souvent confondu avec",
  "col.trained": "Entraîné sur des radios à",
  "col.works": "Fonctionne sur",
  "backend.none": "Aucun",
  "backend.scores": "Score par modèle",
  "backend.routed": "utilisé pour ce signal",
  "backend.notScored": "non noté",
  "backend.datasets": "Jeux de données",
  "backend.dataKind": "Données",
  "backend.trainingWindows": "Fenêtres d'entraînement",
  "backend.licence": "Licence",
  "kind.real": "Réelles",
  "kind.simulated": "Simulées",
  "kind.both": "Réelles et simulées",
  "backend.radios": "Compatibilité des radios",
  "backend.radiosExplain": "Choisissez une radio pour voir quels signaux elle peut capter et classer.",
  "backend.sources": "Sources de données",
  "backend.sourcesExplain": "D'où viennent les enregistrements, et sous quelle licence.",
  "backend.usedFor": "Utilisé pour : {classes}",
  "backend.licenceIssue": "Question de licence",
  "backend.issues": "Problèmes connus et correctifs",
  "backend.issuesExplain": "Problèmes trouvés dans les données, et ce que nous faisons. Source : {source}.",
  "backend.fix": "Correctif : ",
  "issue.open": "Ouvert",
  "issue.in_progress": "En cours",
  "issue.fixed": "Corrigé",
  "backend.run": "Exécution du modèle {run}, {date}",
  "backend.csv": "Télécharger le tableau (CSV)",
  "backend.json": "Télécharger le rapport complet (JSON)",
  "radioShort.hackrf_one": "HackRF",
  "radioShort.rtl_sdr": "RadioHound",
  "radioShort.usrp_b205mini": "B205mini",
  "watch.restricted": "Restreinte ici",
  "watch.any_signal": "Tout signal",
  "watch.drone": "Liaison de drone",
  "watch.safety": "Bande de sécurité",
};

const MESSAGES: Record<Language, Messages> = { en: EN, es: ES, fr: FR };

/** Strings the Laya service sends in English (pipeline/lookup.py, pipeline/context.py). */
type Translations = Record<string, { es: string; fr: string }>;

const KINDS: Translations = {
  "Wi-Fi & Bluetooth": { es: "Wi-Fi y Bluetooth", fr: "Wi-Fi et Bluetooth" },
  Drones: { es: "Drones", fr: "Drones" },
  GPS: { es: "GPS", fr: "GPS" },
  Aircraft: { es: "Aviones", fr: "Avions" },
  Radar: { es: "Radar", fr: "Radar" },
  "Phone networks": { es: "Redes de telefonía", fr: "Réseaux mobiles" },
  "Sensors & gadgets": { es: "Sensores y aparatos", fr: "Capteurs et gadgets" },
  "Radio stations": { es: "Emisoras de radio", fr: "Stations de radio" },
  "Ham radio": { es: "Radioaficionados", fr: "Radioamateurs" },
  "Mystery signals": { es: "Señales misteriosas", fr: "Signaux mystères" },
  Jamming: { es: "Bloqueo de señal", fr: "Brouillage" },
};

const TITLES: Translations = {
  "On the restricted list": { es: "En la lista restringida", fr: "Sur la liste restreinte" },
  "Not on our map": { es: "Fuera de nuestro mapa", fr: "Absent de notre carte" },
  "Something on GPS": { es: "Algo en la banda GPS", fr: "Quelque chose sur le GPS" },
  "Doesn't fit its band": { es: "No encaja en su banda", fr: "Ne correspond pas à sa bande" },
  "Drone that identified itself": { es: "Dron que se identificó", fr: "Drone qui s'est identifié" },
  "Drone with no ID": { es: "Dron sin identificación", fr: "Drone sans identification" },
  "Possible drone": { es: "Posible dron", fr: "Drone possible" },
  "Not usual for this place": { es: "Poco habitual aquí", fr: "Inhabituel ici" },
  "Normal here": { es: "Normal aquí", fr: "Normal ici" },
  "Possible jamming": { es: "Posible bloqueo de señal", fr: "Brouillage possible" },
};

const QUESTIONS: Translations = {
  "Is the signal on GPS dangerous, and what should I check?": {
    es: "¿Es peligrosa la señal en la banda GPS y qué debo revisar?",
    fr: "Le signal sur le GPS est-il dangereux, et que dois-je vérifier ?",
  },
  "What does possible jamming mean, and what should I check?": {
    es: "¿Qué significa un posible bloqueo de señal y qué debo revisar?",
    fr: "Que signifie un brouillage possible, et que dois-je vérifier ?",
  },
  "What should I do about the drone signals?": {
    es: "¿Qué debo hacer con las señales de drones?",
    fr: "Que dois-je faire au sujet des signaux de drones ?",
  },
  "What could the unknown signals be?": {
    es: "¿Qué podrían ser las señales desconocidas?",
    fr: "Que pourraient être les signaux inconnus ?",
  },
  "Explain this report as if I am new to radio.": {
    es: "Explícame este informe como si fuera nuevo en la radio.",
    fr: "Expliquez ce rapport comme si je débutais en radio.",
  },
  "Summarize the classification.": {
    es: "Resume la clasificación.",
    fr: "Résume la classification.",
  },
  "Report anomalies and low-confidence signals.": {
    es: "Informa de las señales inusuales y de las menos seguras.",
    fr: "Signale les signaux inhabituels et les moins sûrs.",
  },
  "Which signal types dominate?": {
    es: "¿Qué tipos de señal predominan?",
    fr: "Quels types de signaux dominent ?",
  },
};
// Built with the site name in pipeline/context.py.
const SITE_QUESTION = /^What is normal at (.+), and why\?$/;

const BADGES: Record<string, MessageKey> = {
  [EN["scan.demoBadge"]]: "scan.demoBadge",
  [EN["scan.andrewBadge"]]: "scan.andrewBadge",
};

export function translate(language: Language, key: MessageKey, vars?: Record<string, string | number>) {
  const text = MESSAGES[language][key] ?? EN[key];
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (match, name: string) => (name in vars ? String(vars[name]) : match));
}

function fromTable(table: Translations, text: string, language: Language) {
  if (language === "en") return text;
  return table[text]?.[language] ?? text;
}

/** Classifier class names (mod-classifier); English comes from model_reliability.json. */
const CLASS_NAMES: Translations = {
  wifi: { es: "Wi-Fi", fr: "Wi-Fi" },
  bluetooth: { es: "Bluetooth", fr: "Bluetooth" },
  drone_link: { es: "Enlace de dron", fr: "Liaison de drone" },
  gnss_jammer: { es: "Inhibidor de GPS", fr: "Brouilleur GPS" },
  lora: { es: "LoRa", fr: "LoRa" },
  other_ism: { es: "Otros sensores y mandos", fr: "Autres capteurs et télécommandes" },
  pulsed_radar: { es: "Radar de impulsos", fr: "Radar à impulsions" },
  background: { es: "Fondo (sin señal)", fr: "Fond (pas de signal)" },
};

/** A classifier class in the chosen language, falling back to its English name or id. */
export function translateClass(signalClass: string, englishName: string | undefined, language: Language) {
  if (language !== "en" && CLASS_NAMES[signalClass]) return CLASS_NAMES[signalClass][language];
  return englishName ?? signalClass;
}

/** An everyday category name ("Drones", "Aircraft"), or the English text when unknown. */
export const translateKind = (kind: string, language: Language) => fromTable(KINDS, kind, language);

/** A site-check title ("Possible drone"), or the English text when unknown. */
export const translateTitle = (title: string, language: Language) => fromTable(TITLES, title, language);

/** A suggested question, so a click asks the chat in the chosen language. */
export function translateQuestion(question: string, language: Language) {
  if (language === "en") return question;
  const site = SITE_QUESTION.exec(question)?.[1];
  if (site) {
    return language === "es" ? `¿Qué es normal en ${site} y por qué?` : `Qu'est-ce qui est normal pour ${site}, et pourquoi ?`;
  }
  return fromTable(QUESTIONS, question, language);
}

/** A scene badge from the Laya service; unknown badges are shown as sent. */
export function translateBadge(badge: string, language: Language) {
  const key = BADGES[badge];
  return key ? translate(language, key) : badge;
}

export function isLanguage(value: unknown): value is Language {
  return LANGUAGES.some((entry) => entry.code === value);
}

const STORAGE_KEY = "argus.language";

type LanguageState = {
  language: Language;
  setLanguage: (language: Language) => void;
  /** Read the saved choice; called once in the browser, after the first render. */
  restore: () => void;
};

export const useLanguage = create<LanguageState>((set) => ({
  language: "en",
  setLanguage: (language) => {
    set({ language });
    try {
      window.localStorage.setItem(STORAGE_KEY, language);
    } catch {
      // Private windows and blocked storage: the choice lasts until the page reloads.
    }
  },
  restore: () => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (isLanguage(saved)) set({ language: saved });
    } catch {
      // Storage unavailable: stay on English.
    }
  },
}));

/** The current language and a translator bound to it. */
export function useT() {
  const language = useLanguage((s) => s.language);
  return useMemo(
    () => ({
      language,
      t: (key: MessageKey, vars?: Record<string, string | number>) => translate(language, key, vars),
    }),
    [language],
  );
}
