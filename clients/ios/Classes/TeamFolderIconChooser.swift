//
//  TeamFolderIconChooser.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import ImageIO
import PhotosUI
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// TeamFolderIconChooser.swift: the icon chooser of a team folder's settings, for whoever may change the team's
/// folders (TeamFolderControls.icon). It offers what the web's icon picker offers (media/js/newsblur/common/
/// icon_picker.js) that the app draws (CustomIconRenderer.swift): the outline icons (lucide) and filled icons
/// (heroicons-solid) the app bundles, in its colors, emoji, and an image from the photo library, which the server makes
/// into the icon. The choice shows in a preview and is sent with Save to the team's own endpoint (TeamFolders.swift
/// TeamFolderSettingChange.icon), never into the person's own folder icons.

/// One category of preset icons, by their names in the icon set.
struct TeamIconCategory {
    let label: String
    let items: [String]
}

/// One category of emoji, each with the English name the filter matches, as the web's picker has them.
struct TeamEmojiCategory {
    let label: String
    let items: [(emoji: String, title: String)]
}

/// What Save sends: an icon of the picker's own, or an image for the server to make into one.
enum TeamFolderIconChoice: Equatable {
    case icon(TeamFolderIcon?)
    case image(Data)
}

/// TeamFolderIconChooser.swift: the choice being made in the chooser, kept apart from drawing so
/// NewsBlurTests/TeamFoldersTests.swift can check it. Every pick is a new choice. The draft is the folder's own icon
/// until something is picked, then an icon picked (preset, emoji or color), a photo loading (its choice number taken,
/// the icon before it still showing), or a photo applied (its PNG, which Save sends). The photo's load itself is kept by
/// TeamFolderIconChooserModel, which stops it for any newer choice; what a load gives is still used only while it is the
/// newest choice, as the last guard.
struct TeamFolderIconDraft: Equatable {
    /// What a photo's load came to.
    enum PhotoOutcome: Equatable {
        case applied
        /// It couldn't be read as an image, which the chooser says.
        case unreadable
        /// A choice made after it stays, and the photo is dropped.
        case stale
    }

    /// The folder's icon when the chooser opened.
    let current: TeamFolderIcon?
    private(set) var icon: TeamFolderIcon?
    /// The PNG of the photo picked, which Save sends.
    private(set) var image: Data?
    /// Counts the choices made, so a photo still loading knows whether one came after it.
    private(set) var choice = 0

    init(current: TeamFolderIcon?) {
        self.current = current
        self.icon = current
    }

    /// Whether Save would change the folder: a photo picked, or an icon the server keeps differently from the folder's
    /// own. A color tapped over an emoji changes nothing the server keeps, so Save stays off for it.
    var changed: Bool { image != nil || TeamFolderIconRules.kept(icon) != TeamFolderIconRules.kept(current) }

    /// The icon a pick builds on: a photo picked has no color or name to keep.
    var base: TeamFolderIcon? { icon?.type == "upload" ? nil : icon }

    mutating func pickColor(_ color: String) { pick(TeamFolderIconRules.color(color, current: base)) }

    mutating func pickPreset(_ name: String, set: String) { pick(TeamFolderIconRules.preset(name, set: set, current: base)) }

    mutating func pickEmoji(_ emoji: String) { pick(TeamFolderIconRules.emoji(emoji, current: base)) }

    /// A photo was picked: every choice before it is out of date, and its load answers with the number this gives.
    mutating func startPhoto() -> Int {
        choice += 1
        return choice
    }

    /// What a photo's load gave, the icon's PNG or nil, used only while its choice is still the newest one.
    mutating func finishPhoto(_ png: Data?, choice: Int) -> PhotoOutcome {
        guard choice == self.choice else { return .stale }
        guard let png else { return .unreadable }
        image = png
        icon = TeamFolderIcon(type: "upload", data: png.base64EncodedString())
        return .applied
    }

    private mutating func pick(_ icon: TeamFolderIcon) {
        choice += 1
        self.icon = icon
        image = nil
    }
}

/// TeamFolderIconChooser.swift: the chooser while it is open: the draft, the error a photo can bring, and the one photo
/// load at most that is out. A newer pick of any kind, Cancel, Save and the chooser closing all stop that load, so a
/// photo something newer replaced is never made into an icon, and the photos picked one after another are never read
/// side by side. NewsBlurTests/TeamFoldersTests.swift hands in its own reading and its own conversion.
@MainActor final class TeamFolderIconChooserModel: ObservableObject {
    @Published private(set) var draft: TeamFolderIconDraft
    @Published private(set) var photoError: String?
    /// The photo load that is out, if one is. Each new one stops the one before, so there is never more than this one.
    private var photoLoad: Task<Void, Never>?
    /// Makes a photo's data into the icon's PNG, off the main actor (TeamFolderIconPalette.iconImage).
    private let makeIcon: @Sendable (Data) -> Data?

    init(current: TeamFolderIcon?, makeIcon: @escaping @Sendable (Data) -> Data? = { TeamFolderIconPalette.iconImage($0) }) {
        draft = TeamFolderIconDraft(current: current)
        self.makeIcon = makeIcon
    }

    func pickColor(_ color: String) {
        stopPhoto()
        draft.pickColor(color)
    }

    func pickPreset(_ name: String, set: String) {
        stopPhoto()
        draft.pickPreset(name, set: set)
    }

    func pickEmoji(_ emoji: String) {
        stopPhoto()
        draft.pickEmoji(emoji)
    }

    /// A photo was picked, and read reads its data (PhotosPickerItem.loadTransferable in the chooser). The load before
    /// it stops. A load stopped before its task first runs reads nothing; one stopped while it reads drops the data it
    /// gets and makes nothing of it; a conversion already under way finishes off the main actor and is dropped, with
    /// nothing the person sees waiting for it. The task is returned so a test can wait for it to end.
    @discardableResult
    func pickPhoto(_ read: @escaping @MainActor () async -> Data?) -> Task<Void, Never> {
        stopPhoto()
        photoError = nil
        let choice = draft.startPhoto()
        let makeIcon = makeIcon
        let load = Task { @MainActor [weak self] in
            // TeamFolderIconChooser.swift: a newer choice can stop the load before this task's first turn.
            guard !Task.isCancelled else { return }
            let data = await read()
            guard !Task.isCancelled else { return }
            var png: Data?
            if let data {
                png = await Task.detached(priority: .userInitiated) { makeIcon(data) }.value
            }
            guard !Task.isCancelled, let self else { return }
            self.photoLoad = nil
            if self.draft.finishPhoto(png, choice: choice) == .unreadable {
                self.photoError = NBLocalization.text("That image couldn't be read. Choose another one.")
            }
        }
        photoLoad = load
        return load
    }

    /// What Save sends, which also stops a photo still loading: the choice Save sends is the one already made.
    func choiceToSave() -> TeamFolderIconChoice {
        stopPhoto()
        if let image = draft.image {
            return .image(image)
        }
        return .icon(draft.icon)
    }

    /// Stops the photo load that is out, if one is: for a newer pick, Cancel, Save and the chooser closing.
    func stopPhoto() {
        photoLoad?.cancel()
        photoLoad = nil
    }
}

/// TeamFolderIconChooser.swift: the web picker's icons, emoji and colors, in its order (icon_picker.js
/// PRESET_ICON_CATEGORIES, FILLED_ICON_CATEGORIES, EMOJI_CATEGORIES, COLOR_PALETTE). Every icon named here is bundled
/// in Resources/Icons. A category with no label goes on from the one before it.
enum TeamFolderIconPalette {
    static var outline: [TeamIconCategory] {
        [
            TeamIconCategory(label: NBLocalization.text("Files"), items: ["folder", "folder-open", "folder-archive", "folder-check", "folder-cog", "folder-heart", "folder-minus", "folder-plus", "folders", "file", "file-text", "file-badge", "file-check", "file-cog", "file-lock", "files", "archive", "clipboard", "inbox", "layers"]),
            TeamIconCategory(label: NBLocalization.text("Places"), items: ["home", "house", "building", "building-2", "store", "landmark", "factory", "warehouse", "castle", "church", "hospital", "tent", "mountain", "fence", "school"]),
            TeamIconCategory(label: NBLocalization.text("Favorites"), items: ["star", "heart", "heart-handshake", "bookmark", "flag", "tag", "tags", "award", "crown", "gem", "diamond", "sparkles", "trophy", "medal"]),
            TeamIconCategory(label: NBLocalization.text("Reading"), items: ["book", "book-open", "book-marked", "library", "newspaper", "scroll", "notebook", "graduation-cap", "brain", "kanban", "sticker"]),
            TeamIconCategory(label: NBLocalization.text("Audio"), items: ["music", "headphones", "headset", "mic", "radio", "podcast", "disc", "album", "boom-box", "cassette-tape", "speaker", "drum", "bluetooth", "signal"]),
            TeamIconCategory(label: NBLocalization.text("Visual"), items: ["video", "video-off", "film", "tv", "monitor", "camera", "image", "images", "eye", "eye-off", "picture-in-picture", "youtube"]),
            TeamIconCategory(label: NBLocalization.text("Games"), items: ["gamepad-2", "joystick", "dice-5", "puzzle", "drama", "wand", "wand-2", "origami"]),
            TeamIconCategory(label: NBLocalization.text("Sports"), items: ["volleyball", "dumbbell", "target", "bike", "trophy", "medal", "thumbs-up"]),
            TeamIconCategory(label: NBLocalization.text("Travel"), items: ["plane", "ship", "sailboat", "rocket", "train", "bus", "car", "tractor", "cable-car", "backpack", "compass", "navigation", "map", "map-pin"]),
            TeamIconCategory(label: NBLocalization.text("Tech"), items: ["code", "terminal", "database", "server", "cpu", "hard-drive", "laptop", "computer", "keyboard", "mouse", "printer", "usb", "wifi", "globe", "rss", "git-merge", "git-branch", "webhook", "scan", "settings"]),
            TeamIconCategory(label: NBLocalization.text("Nature"), items: ["sun", "sun-dim", "sun-snow", "sunrise", "sunset", "moon", "cloud", "umbrella", "tree-pine", "tree-deciduous", "flower-2", "leaf", "clover", "droplets", "snowflake", "wind", "haze", "orbit", "earth"]),
            TeamIconCategory(label: NBLocalization.text("Animals"), items: ["bird", "cat", "dog", "fish", "rabbit", "turtle", "bug", "feather", "egg", "baby", "shrimp"]),
            TeamIconCategory(label: NBLocalization.text("Food"), items: ["coffee", "utensils", "chef-hat", "pizza", "sandwich", "croissant", "apple", "banana", "cherry", "citrus", "grape", "carrot", "beef", "drumstick", "soup", "popcorn", "cake", "cookie", "lollipop", "popsicle", "ice-cream-cone", "flame", "wine", "martini", "bottle-wine", "cup-soda", "milk"]),
            TeamIconCategory(label: NBLocalization.text("Shopping"), items: ["shopping-cart", "shopping-bag", "shopping-basket", "gift", "package", "wallet", "credit-card", "coins", "piggy-bank", "box", "briefcase", "ticket", "barcode"]),
            TeamIconCategory(label: NBLocalization.text("Home"), items: ["bed", "bath", "lamp", "lamp-ceiling", "lamp-desk", "lamp-floor", "refrigerator", "washing-machine"]),
            TeamIconCategory(label: NBLocalization.text("Health"), items: ["stethoscope", "syringe", "thermometer", "thermometer-sun", "test-tube", "microscope"]),
            TeamIconCategory(label: NBLocalization.text("Fashion"), items: ["shirt", "glasses", "watch"]),
            TeamIconCategory(label: NBLocalization.text("Tools"), items: ["hammer", "wrench", "scissors", "ruler", "highlighter", "paintbrush", "palette", "brush", "pen", "pencil-line", "stamp", "key", "lock", "link", "magnet", "plug", "battery", "flashlight", "hourglass", "timer", "clock", "calendar"]),
            TeamIconCategory(label: NBLocalization.text("Social"), items: ["mail", "mailbox", "message-square", "message-circle", "phone", "at-sign", "send", "users", "user", "contact", "hand", "handshake", "megaphone", "share-2"]),
            TeamIconCategory(label: NBLocalization.text("Status"), items: ["circle-check", "circle-x", "repeat", "undo", "upload", "search", "trash", "x", "recycle"]),
            TeamIconCategory(label: NBLocalization.text("Misc"), items: ["anchor", "axe", "barrel", "bell", "binoculars", "bone", "candy", "cone", "construction", "fan", "fuel", "hash", "hop", "logs", "milestone", "pin", "satellite", "skull", "slice", "sword", "table", "telescope", "traffic-cone", "vegan", "weight", "wheat", "zap", "atom", "dna", "hexagon", "triangle", "circle", "square", "octagon", "lightbulb"]),
        ]
    }

    static var filled: [TeamIconCategory] {
        [
            TeamIconCategory(label: NBLocalization.text("Files"), items: ["folder", "folder-open", "folder-plus", "folder-minus", "folder-arrow-down", "document", "document-text", "document-chart-bar", "document-check", "document-duplicate", "document-plus", "document-minus", "document-arrow-down", "document-arrow-up", "document-magnifying-glass", "archive-box", "clipboard", "clipboard-document", "clipboard-document-check", "clipboard-document-list", "inbox", "inbox-arrow-down", "inbox-stack", "rectangle-stack", "circle-stack", "square-3-stack-3d"]),
            TeamIconCategory(label: NBLocalization.text("Places"), items: ["home", "home-modern", "building-office", "building-office-2", "building-library", "building-storefront", "map", "map-pin", "globe-alt", "globe-americas", "globe-asia-australia", "globe-europe-africa", "academic-cap", "briefcase"]),
            TeamIconCategory(label: NBLocalization.text("People"), items: ["users", "user", "user-circle", "user-group", "user-plus", "user-minus", "face-smile", "face-frown", "identification", "hand-raised", "hand-thumb-up", "hand-thumb-down"]),
            TeamIconCategory(label: NBLocalization.text("Messages"), items: ["envelope", "envelope-open", "phone", "megaphone", "chat-bubble-left", "chat-bubble-bottom-center", "chat-bubble-left-right", "chat-bubble-oval-left", "chat-bubble-oval-left-ellipsis", "paper-airplane", "at-symbol", "hashtag", "signal", "signal-slash", "share"]),
            TeamIconCategory(label: NBLocalization.text("Media"), items: ["musical-note", "film", "camera", "photo", "video-camera", "tv", "radio", "play", "play-circle", "pause", "pause-circle", "play-pause", "stop", "backward", "forward", "speaker-wave", "speaker-x-mark", "microphone", "gif"]),
            TeamIconCategory(label: NBLocalization.text("Markers"), items: ["star", "heart", "bookmark", "bookmark-square", "bookmark-slash", "flag", "tag", "sparkles", "trophy", "gift", "ticket", "cake", "check-badge"]),
            TeamIconCategory(label: NBLocalization.text("Creative"), items: ["book-open", "newspaper", "pencil", "paint-brush", "scissors", "paper-clip", "light-bulb", "puzzle-piece", "swatch", "eye", "eye-slash", "eye-dropper", "viewfinder-circle", "italic", "underline", "strikethrough"]),
            TeamIconCategory(label: NBLocalization.text("Finance"), items: ["shopping-cart", "shopping-bag", "wallet", "banknotes", "credit-card", "currency-dollar", "receipt-percent", "calculator", "chart-bar", "chart-bar-square", "chart-pie", "presentation-chart-bar", "presentation-chart-line", "table-cells", "arrow-trending-up", "arrow-trending-down"]),
            TeamIconCategory(label: NBLocalization.text("Devices"), items: ["computer-desktop", "device-phone-mobile", "device-tablet", "printer", "server", "server-stack", "cpu-chip", "wifi", "code-bracket", "command-line", "window", "battery-100", "battery-50", "battery-0", "power"]),
            TeamIconCategory(label: NBLocalization.text("Tools"), items: ["cog-6-tooth", "cog-8-tooth", "cog", "wrench", "wrench-screwdriver", "adjustments-horizontal", "funnel", "bars-3", "bars-2", "bars-4", "list-bullet", "numbered-list", "queue-list", "magnifying-glass", "key", "lock-closed", "lock-open", "bell", "bell-alert", "bell-slash", "trash"]),
            TeamIconCategory(label: NBLocalization.text("Security"), items: ["finger-print", "shield-check", "link", "qr-code", "rss", "no-symbol"]),
            TeamIconCategory(label: NBLocalization.text("Weather"), items: ["sun", "moon", "cloud", "cloud-arrow-down", "cloud-arrow-up", "fire", "bolt", "bolt-slash"]),
            TeamIconCategory(label: NBLocalization.text("Science"), items: ["beaker", "bug-ant", "scale", "lifebuoy", "variable", "cube", "cube-transparent"]),
            TeamIconCategory(label: NBLocalization.text("Objects"), items: ["truck", "rocket-launch", "square-2-stack", "squares-2x2", "squares-plus", "view-columns", "language", "clock", "calendar", "calendar-days", "calendar-date-range"]),
            TeamIconCategory(label: NBLocalization.text("Arrows"), items: ["arrow-path", "arrow-down-tray", "arrow-up-tray", "arrow-up-circle", "arrow-down-circle", "arrows-pointing-out", "arrows-pointing-in", "chevron-up", "chevron-down", "chevron-left", "chevron-right", "chevron-double-up", "chevron-double-down", "chevron-double-left", "chevron-double-right", "backspace"]),
            TeamIconCategory(label: NBLocalization.text("Status"), items: ["check-circle", "check", "x-circle", "x-mark", "plus-circle", "plus", "minus-circle", "minus", "question-mark-circle", "exclamation-circle", "exclamation-triangle", "information-circle", "ellipsis-horizontal", "ellipsis-vertical", "ellipsis-horizontal-circle"]),
            TeamIconCategory(label: NBLocalization.text("Cursors"), items: ["cursor-arrow-rays", "cursor-arrow-ripple"]),
        ]
    }

    static var emoji: [TeamEmojiCategory] {
        [
            TeamEmojiCategory(label: NBLocalization.text("Files"), items: [("📁", "Folder"), ("📂", "Open folder"), ("📚", "Books"), ("📖", "Open book"), ("📰", "Newspaper"), ("📄", "Document"), ("📑", "Bookmarks"), ("📋", "Clipboard"), ("📝", "Memo"), ("✏️", "Pencil"), ("🗂️", "Card dividers"), ("📎", "Paperclip"), ("📌", "Pushpin"), ("🗃️", "Card file box"), ("📓", "Notebook")]),
            TeamEmojiCategory(label: NBLocalization.text("Tech"), items: [("💻", "Laptop"), ("📱", "Phone"), ("📺", "Television"), ("🎬", "Clapperboard"), ("🎵", "Music"), ("🎧", "Headphones"), ("🎮", "Game controller"), ("📷", "Camera"), ("📹", "Video camera"), ("🖨️", "Printer"), ("⌨️", "Keyboard"), ("🖥️", "Desktop"), ("🖱️", "Mouse"), ("💾", "Floppy disk"), ("📡", "Satellite dish")]),
            TeamEmojiCategory(label: NBLocalization.text("Stars"), items: [("⭐", "Star"), ("🌟", "Glowing star"), ("✨", "Sparkles"), ("💫", "Dizzy star"), ("⚡", "Lightning"), ("🔥", "Fire"), ("💥", "Explosion"), ("❄️", "Snowflake"), ("🌈", "Rainbow"), ("🎇", "Sparkler"), ("🎆", "Fireworks"), ("💎", "Gem"), ("🔮", "Crystal ball"), ("🪩", "Disco ball"), ("☄️", "Comet")]),
            TeamEmojiCategory(label: NBLocalization.text("Weather"), items: [("☀️", "Sun"), ("🌙", "Crescent moon"), ("☁️", "Cloud"), ("🌧️", "Rain"), ("⛈️", "Thunderstorm"), ("🌪️", "Tornado"), ("🌊", "Wave"), ("💧", "Droplet"), ("🌤️", "Mostly sunny"), ("🌥️", "Mostly cloudy"), ("🌦️", "Sun and rain"), ("🌬️", "Wind"), ("☔", "Umbrella"), ("🌫️", "Fog"), ("⛅", "Partly cloudy")]),
            TeamEmojiCategory(label: NBLocalization.text("Nature"), items: [("🌲", "Evergreen"), ("🌳", "Deciduous tree"), ("🌴", "Palm tree"), ("🌻", "Sunflower"), ("🌺", "Hibiscus"), ("🌸", "Cherry blossom"), ("🌷", "Tulip"), ("🌹", "Rose"), ("🍀", "Four leaf clover"), ("🌿", "Herb"), ("💐", "Bouquet"), ("🪻", "Hyacinth"), ("🪷", "Lotus"), ("🌼", "Blossom"), ("🏵️", "Rosette")]),
            TeamEmojiCategory(label: "", items: [("🍂", "Fallen leaf"), ("🍁", "Maple leaf"), ("🌵", "Cactus"), ("🌾", "Sheaf of rice"), ("🌱", "Seedling"), ("🪴", "Potted plant"), ("🎋", "Tanabata tree"), ("🎍", "Pine decoration"), ("🍃", "Leaves"), ("☘️", "Shamrock"), ("🪹", "Nest"), ("🪸", "Coral"), ("🍄", "Mushroom"), ("🪵", "Wood"), ("🪨", "Rock")]),
            TeamEmojiCategory(label: NBLocalization.text("Food"), items: [("☕", "Coffee"), ("🍵", "Tea"), ("🍺", "Beer"), ("🍷", "Wine"), ("🥤", "Cup with straw"), ("🧃", "Juice box"), ("🍽️", "Place setting"), ("🍴", "Fork and knife"), ("🥢", "Chopsticks"), ("🧂", "Salt"), ("🍶", "Sake"), ("🥂", "Clinking glasses"), ("🍸", "Cocktail"), ("🫖", "Teapot"), ("🥛", "Milk")]),
            TeamEmojiCategory(label: "", items: [("🍕", "Pizza"), ("🍔", "Hamburger"), ("🍟", "French fries"), ("🌮", "Taco"), ("🍜", "Noodles"), ("🍣", "Sushi"), ("🍰", "Cake"), ("🍩", "Doughnut"), ("🍎", "Apple"), ("🍇", "Grapes"), ("🥑", "Avocado"), ("🍓", "Strawberry"), ("🌽", "Corn"), ("🧁", "Cupcake"), ("🥐", "Croissant")]),
            TeamEmojiCategory(label: NBLocalization.text("Animals"), items: [("🐶", "Dog"), ("🐱", "Cat"), ("🐦", "Bird"), ("🐟", "Fish"), ("🦋", "Butterfly"), ("🐝", "Bee"), ("🦊", "Fox"), ("🐼", "Panda"), ("🦁", "Lion"), ("🐸", "Frog"), ("🐧", "Penguin"), ("🦜", "Parrot"), ("🐙", "Octopus"), ("🐞", "Ladybug"), ("🦒", "Giraffe")]),
            TeamEmojiCategory(label: "", items: [("🦄", "Unicorn"), ("🐯", "Tiger"), ("🐻", "Bear"), ("🐨", "Koala"), ("🐰", "Rabbit"), ("🦉", "Owl"), ("🦅", "Eagle"), ("🐢", "Turtle"), ("🐬", "Dolphin"), ("🦈", "Shark"), ("🐘", "Elephant"), ("🦩", "Flamingo"), ("🐺", "Wolf"), ("🦝", "Raccoon"), ("🐳", "Whale")]),
            TeamEmojiCategory(label: NBLocalization.text("Places"), items: [("🏠", "House"), ("🏢", "Office building"), ("🏫", "School"), ("🏥", "Hospital"), ("🏰", "Castle"), ("⛪", "Church"), ("🕌", "Mosque"), ("🗼", "Tower"), ("🏛️", "Classical building"), ("🎪", "Circus tent"), ("🏟️", "Stadium"), ("🗽", "Statue of Liberty"), ("⛩️", "Shrine"), ("🏗️", "Construction"), ("🏘️", "Houses")]),
            TeamEmojiCategory(label: NBLocalization.text("Transport"), items: [("✈️", "Airplane"), ("🚗", "Car"), ("🚲", "Bicycle"), ("🚀", "Rocket"), ("⛵", "Sailboat"), ("🚂", "Train"), ("🚁", "Helicopter"), ("🛸", "Flying saucer"), ("🏎️", "Race car"), ("🚌", "Bus"), ("🛶", "Canoe"), ("🚢", "Ship"), ("🛵", "Scooter"), ("🚃", "Railway car"), ("🛩️", "Small airplane")]),
            TeamEmojiCategory(label: NBLocalization.text("Sports"), items: [("⚽", "Soccer"), ("🏀", "Basketball"), ("🎾", "Tennis"), ("🎯", "Bullseye"), ("🏆", "Trophy"), ("🎭", "Performing arts"), ("🎨", "Art palette"), ("🎸", "Guitar"), ("🎹", "Piano"), ("🏋️", "Weightlifting"), ("🏈", "Football"), ("🎳", "Bowling"), ("🏓", "Ping pong"), ("🥊", "Boxing"), ("🎺", "Trumpet")]),
            TeamEmojiCategory(label: NBLocalization.text("Hearts"), items: [("❤️", "Red heart"), ("💛", "Yellow heart"), ("💚", "Green heart"), ("💙", "Blue heart"), ("💜", "Purple heart"), ("🧡", "Orange heart"), ("🖤", "Black heart"), ("🤍", "White heart"), ("💖", "Sparkling heart"), ("💝", "Heart with ribbon"), ("💗", "Growing heart"), ("💞", "Revolving hearts"), ("💕", "Two hearts"), ("🤎", "Brown heart"), ("❣️", "Heart exclamation")]),
            TeamEmojiCategory(label: NBLocalization.text("Status"), items: [("✅", "Check mark"), ("❌", "Cross mark"), ("⚠️", "Warning"), ("ℹ️", "Info"), ("❓", "Question"), ("🔔", "Bell"), ("🔒", "Lock"), ("🔑", "Key"), ("💡", "Light bulb"), ("🎁", "Gift"), ("🔗", "Link"), ("⏰", "Alarm clock"), ("📢", "Loudspeaker"), ("🚫", "Prohibited"), ("✳️", "Sparkle")]),
            TeamEmojiCategory(label: NBLocalization.text("Objects"), items: [("💰", "Money bag"), ("💼", "Briefcase"), ("🎓", "Graduation cap"), ("🏅", "Medal"), ("💎", "Gem stone"), ("🛒", "Shopping cart"), ("🌍", "Globe Europe"), ("🌎", "Globe Americas"), ("🌏", "Globe Asia"), ("🗺️", "World map"), ("🧲", "Magnet"), ("🔭", "Telescope"), ("🧪", "Test tube"), ("💊", "Pill"), ("🪙", "Coin")]),
            TeamEmojiCategory(label: NBLocalization.text("Faces"), items: [("😀", "Grinning"), ("😊", "Smiling"), ("🥳", "Party face"), ("🤔", "Thinking"), ("😎", "Cool"), ("🤩", "Star-struck"), ("🙄", "Eye roll"), ("😴", "Sleeping"), ("🤗", "Hugging"), ("🥰", "Love face"), ("😂", "Laughing"), ("🫡", "Salute"), ("😇", "Halo"), ("🤓", "Nerd"), ("😏", "Smirk")]),
            TeamEmojiCategory(label: NBLocalization.text("Gestures"), items: [("👍", "Thumbs up"), ("👎", "Thumbs down"), ("👋", "Wave"), ("✋", "Raised hand"), ("🤝", "Handshake"), ("🙏", "Pray"), ("👏", "Clap"), ("🎉", "Party popper"), ("🎊", "Confetti"), ("🔖", "Bookmark"), ("✌️", "Peace"), ("🤞", "Crossed fingers"), ("👆", "Point up"), ("💪", "Flexed bicep"), ("🫶", "Heart hands")]),
        ]
    }

    static let colors = [
        "#f5f5f5", "#ffcdd2", "#f8bbd0", "#e1bee7", "#c5cae9", "#bbdefb", "#b3e5fc", "#b2dfdb", "#c8e6c9", "#dcedc8", "#fff9c4", "#ffe0b2",
        "#e0e0e0", "#ef9a9a", "#f48fb1", "#ce93d8", "#9fa8da", "#90caf9", "#81d4fa", "#80cbc4", "#a5d6a7", "#c5e1a5", "#fff59d", "#ffcc80",
        "#bdbdbd", "#e57373", "#f06292", "#ba68c8", "#7986cb", "#64b5f6", "#4fc3f7", "#4db6ac", "#81c784", "#aed581", "#fff176", "#ffb74d",
        "#9e9e9e", "#f44336", "#ec407a", "#ab47bc", "#5c6bc0", "#42a5f5", "#29b6f6", "#26a69a", "#66bb6a", "#9ccc65", "#ffee58", "#ffa726",
        "#757575", "#e53935", "#d81b60", "#8e24aa", "#3f51b5", "#1e88e5", "#039be5", "#00897b", "#43a047", "#7cb342", "#fdd835", "#ff9800",
        "#616161", "#c62828", "#ad1457", "#6a1b9a", "#303f9f", "#1565c0", "#0277bd", "#00695c", "#2e7d32", "#558b2f", "#f9a825", "#ef6c00",
        "#424242", "#b71c1c", "#880e4f", "#4a148c", "#1a237e", "#0d47a1", "#01579b", "#004d40", "#1b5e20", "#33691e", "#f57f17", "#e65100",
    ]

    /// Whether an icon or emoji stays under what is typed in the filter: every word of it is in its name, read with
    /// spaces for dashes, or in its category, as the web's filter matches names (icon_picker.js filter_icons).
    static func matches(_ query: String, name: String, category: String) -> Bool {
        let words = query.lowercased().split(whereSeparator: \.isWhitespace)
        guard !words.isEmpty else { return true }
        let haystack = (name.replacingOccurrences(of: "-", with: " ") + " " + category).lowercased()
        return words.allSatisfy { haystack.contains($0) }
    }

    /// An image from the photo library as the icon's PNG: no side longer than 256 pixels, as the server makes a 128
    /// point square of it (apps/reader/views.py _process_icon_upload). Image I/O decodes it straight to that size, so a
    /// camera photo is never decoded whole, and it runs on whatever thread calls it: the chooser calls it off the main
    /// actor. Nil when it can't be read as an image.
    nonisolated static func iconImage(_ data: Data) -> Data? {
        guard let source = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary),
              CGImageSourceGetCount(source) > 0 else { return nil }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: 256,
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary),
              image.width > 0, image.height > 0 else { return nil }
        let png = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(png as CFMutableData, UTType.png.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(destination, image, nil)
        return CGImageDestinationFinalize(destination) ? png as Data : nil
    }
}

/// The chooser, a sheet over the folder's settings: a preview of the icon chosen with the folder's name, an image from
/// the photo library, the colors, a filter, and the outline icons, filled icons and emoji. Save sends the choice;
/// Cancel leaves the folder as it was.
struct TeamFolderIconChooser: View {
    let folderTitle: String
    let isRoot: Bool
    let current: TeamFolderIcon?
    let close: () -> Void
    let save: (TeamFolderIconChoice) -> Void

    @StateObject private var model: TeamFolderIconChooserModel
    @State private var filter = ""
    @State private var photo: PhotosPickerItem?

    /// model is handed in only by NewsBlurTests/TeamFoldersTests.swift; the chooser otherwise makes its own.
    init(folderTitle: String, isRoot: Bool, current: TeamFolderIcon?, model: TeamFolderIconChooserModel? = nil,
         close: @escaping () -> Void, save: @escaping (TeamFolderIconChoice) -> Void) {
        self.folderTitle = folderTitle
        self.isRoot = isRoot
        self.current = current
        self.close = close
        self.save = save
        _model = StateObject(wrappedValue: model ?? TeamFolderIconChooserModel(current: current))
    }

    private var draft: TeamFolderIconDraft { model.draft }

    private var base: TeamFolderIcon? { draft.base }

    /// The color the grid's icons are drawn in: the one picked, or the theme's text color a preset with none takes
    /// (CustomIconRenderer.takesThemeTextColor).
    private var tint: Color {
        guard let color = draft.icon?.color, color != TeamFolderIcon.noColor, let ui = CustomIconRenderer.colorFromHex(color) else {
            return Color(CustomIconRenderer.themeTextColor)
        }
        return Color(ui)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    preview
                    upload
                    section(NBLocalization.text("Color")) { colors }
                    TextField(NBLocalization.text("Filter icons..."), text: $filter)
                        .teamField()
                        .accessibilityIdentifier("team-icon-filter")
                    icons(NBLocalization.text("Outline Icons"), TeamFolderIconPalette.outline, set: "lucide")
                    icons(NBLocalization.text("Filled Icons"), TeamFolderIconPalette.filled, set: "heroicons-solid")
                    emoji
                }
                .padding(20)
            }
            .scrollDismissesKeyboard(.immediately)
            .background(TeamSheetLook.background.ignoresSafeArea())
            .navigationTitle(NBLocalization.text("Icon"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Cancel")) {
                        model.stopPhoto()
                        close()
                    }
                    .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(NBLocalization.text("Save")) { save(model.choiceToSave()) }
                        .disabled(!draft.changed)
                        .accessibilityIdentifier("team-icon-save")
                }
            }
        }
        .preferredColorScheme(ThemeManager.shared.isDarkTheme ? .dark : .light)
        .onChange(of: photo) { _, item in load(item) }
        // TeamFolderIconChooser.swift: the sheet swiped away closes the chooser too, and stops a photo still loading.
        .onDisappear { model.stopPhoto() }
    }

    private var preview: some View {
        HStack(spacing: 14) {
            TeamFolderIconView(icon: draft.icon?.payload, isRoot: isRoot, size: 40)
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: folderTitle)
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 17, .headline))
                    .foregroundColor(TeamSheetLook.text)
                    .lineLimit(2)
                TeamDetailLine(text: NBLocalization.text("Everyone who gets the folder sees it in their feed list."))
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("team-icon-preview")
    }

    private var upload: some View {
        VStack(alignment: .leading, spacing: 6) {
            PhotosPicker(selection: $photo, matching: .images) {
                HStack(spacing: 12) {
                    Image(systemName: "photo.on.rectangle")
                        .font(.system(size: 20))
                        .foregroundColor(TeamSheetLook.accent)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(NBLocalization.text("Upload Custom Image"))
                            .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                            .foregroundColor(TeamSheetLook.text)
                        TeamDetailLine(text: NBLocalization.text("An image from your photos, made into a small square icon."))
                    }
                    Spacer(minLength: 0)
                }
                .padding(12)
                .background(RoundedRectangle(cornerRadius: 12).fill(TeamSheetLook.rowBackground))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("team-icon-upload")
            TeamErrorText(text: model.photoError)
        }
    }

    private var colors: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 12), spacing: 6) {
            ForEach(TeamFolderIconPalette.colors, id: \.self) { color in
                let picked = base?.color == color
                Button {
                    model.pickColor(color)
                } label: {
                    Circle()
                        .fill(Color(CustomIconRenderer.colorFromHex(color) ?? .gray))
                        .overlay(Circle().stroke(TeamSheetLook.separator, lineWidth: 0.5))
                        .overlay(Circle().stroke(TeamSheetLook.text, lineWidth: picked ? 2 : 0).padding(-3))
                        .aspectRatio(1, contentMode: .fit)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(color)
                .accessibilityAddTraits(picked ? [.isSelected, .isButton] : .isButton)
            }
        }
        .padding(.horizontal, 3)
    }

    @ViewBuilder private func icons(_ title: String, _ categories: [TeamIconCategory], set: String) -> some View {
        let shown = categories.map { category in
            (category.label, category.items.filter { TeamFolderIconPalette.matches(filter, name: $0, category: category.label) })
        }.filter { !$0.1.isEmpty }
        if !shown.isEmpty {
            section(title) {
                ForEach(Array(shown.enumerated()), id: \.offset) { _, category in
                    label(category.0)
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 40), spacing: 6)], spacing: 6) {
                        ForEach(category.1, id: \.self) { name in
                            let picked = base?.type == "preset" && base?.data == name && (base?.set ?? "lucide") == set
                            Button {
                                model.pickPreset(name, set: set)
                            } label: {
                                Group {
                                    if let template = TeamFolderLook.presetTemplate(name, set: set) {
                                        Image(uiImage: template).resizable().scaledToFit().foregroundColor(tint)
                                    }
                                }
                                .frame(width: 22, height: 22)
                                .frame(width: 40, height: 40)
                                .background(RoundedRectangle(cornerRadius: 8).fill(picked ? TeamSheetLook.accent.opacity(0.18) : Color.clear))
                                .overlay(RoundedRectangle(cornerRadius: 8).stroke(picked ? TeamSheetLook.accent : Color.clear, lineWidth: 1.5))
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel(name.replacingOccurrences(of: "-", with: " "))
                            .accessibilityAddTraits(picked ? [.isSelected, .isButton] : .isButton)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder private var emoji: some View {
        var heading = ""
        let shown: [(String, [(emoji: String, title: String)])] = TeamFolderIconPalette.emoji.compactMap { category in
            if !category.label.isEmpty { heading = category.label }
            let items = category.items.filter { TeamFolderIconPalette.matches(filter, name: $0.title, category: heading) }
            return items.isEmpty ? nil : (category.label, items)
        }
        if !shown.isEmpty {
            section(NBLocalization.text("Emoji")) {
                ForEach(Array(shown.enumerated()), id: \.offset) { _, category in
                    if !category.0.isEmpty { label(category.0) }
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 40), spacing: 6)], spacing: 6) {
                        ForEach(category.1, id: \.emoji) { entry in
                            let picked = base?.type == "emoji" && base?.data == entry.emoji
                            Button {
                                model.pickEmoji(entry.emoji)
                            } label: {
                                Text(verbatim: entry.emoji)
                                    .font(.system(size: 24))
                                    .frame(width: 40, height: 40)
                                    .background(RoundedRectangle(cornerRadius: 8).fill(picked ? TeamSheetLook.accent.opacity(0.18) : Color.clear))
                                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(picked ? TeamSheetLook.accent : Color.clear, lineWidth: 1.5))
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(picked ? [.isSelected, .isButton] : .isButton)
                        }
                    }
                }
            }
        }
    }

    private func section<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(verbatim: title.uppercased())
                .font(TeamSheetLook.font("WhitneySSm-Medium", 12, .caption))
                .foregroundColor(TeamSheetLook.detail)
                .accessibilityAddTraits(.isHeader)
            content()
        }
    }

    private func label(_ text: String) -> some View {
        Text(verbatim: text)
            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
            .foregroundColor(TeamSheetLook.detail)
            .padding(.top, 4)
    }

    /// TeamFolderIconChooser.swift hands the image picked to the model, which reads it, makes it the icon's size off the
    /// main actor and shows it in the preview, unless something newer stopped it first (TeamFolderIconChooserModel).
    private func load(_ item: PhotosPickerItem?) {
        guard let item else { return }
        model.pickPhoto { try? await item.loadTransferable(type: Data.self) }
    }
}
