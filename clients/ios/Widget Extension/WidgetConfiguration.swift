// WidgetConfiguration.swift exposes one folder or site per widget in the system editor.
import AppIntents
import Foundation

private extension WidgetStorySource {
    var pickerTitle: LocalizedStringResource {
        switch self {
        case .infrequent: return LocalizedStringResource("Infrequent Site Stories")
        case .widelyRead: return LocalizedStringResource("Widely Read Stories")
        case .longReads: return LocalizedStringResource("Long Reads")
        case .goodReads: return LocalizedStringResource("Good Reads")
        case .timelessReads: return LocalizedStringResource("Timeless Reads")
        }
    }
}

struct NewsBlurWidgetConfiguration: WidgetConfigurationIntent {
    static var title: LocalizedStringResource = "NewsBlur"
    static var description = IntentDescription(LocalizedStringResource("Choose a folder or site for this widget."))

    @Parameter(title: LocalizedStringResource("Folder or site"))
    var source: WidgetSourceEntity?

    static var parameterSummary: some ParameterSummary {
        Summary { \.$source }
    }
}

struct WidgetSourceEntity: AppEntity {
    static var typeDisplayRepresentation: TypeDisplayRepresentation = TypeDisplayRepresentation(name: LocalizedStringResource("Folder or site"))
    static var defaultQuery = WidgetSourceQuery()
    let id: String
    let name: String
    var favicon: Data? = nil
    var isTeamFolder: Bool = false

    var displayRepresentation: DisplayRepresentation {
        if let title = builtInTitle { return DisplayRepresentation(title: title) }
        if let favicon { return DisplayRepresentation(title: "\(name)", image: .init(data: favicon, isTemplate: false)) }
        if isTeamFolder {
            return DisplayRepresentation(title: "\(name)", image: .init(systemName: "person.2.fill"))
        }
        return DisplayRepresentation(title: "\(name)", image: .init(systemName: id.hasPrefix("folder:") ? "folder" : "dot.radiowaves.left.and.right"))
    }

    var builtInTitle: LocalizedStringResource? {
        id == "all" ? LocalizedStringResource("All Site Stories") : WidgetStorySource(rawValue: id)?.pickerTitle
    }

    static let all = WidgetSourceEntity(id: "all", name: "")
    static let builtIns = [all] + WidgetStorySource.allCases.map { WidgetSourceEntity(id: $0.rawValue, name: "") }
}

struct WidgetSourceQuery: EntityStringQuery {
    typealias Result = IntentItemCollection<WidgetSourceEntity>

    func entities(for identifiers: [String]) async throws -> [WidgetSourceEntity] {
        lazy var catalog = WidgetSourceCatalog.load()
        return identifiers.map { id in
            if let builtIn = WidgetSourceEntity.builtIns.first(where: { $0.id == id }) { return builtIn }
            let isTeamFolder = catalog.isTeamFolder(source: id)
            let name = id.hasPrefix("folder:") ? String(id.dropFirst(7)) :
                catalog.feeds[String(id.dropFirst(5))]?["feed_title"] as? String ?? String(id.dropFirst(5))
            // WidgetConfiguration.swift retains deleted selections so they never silently become All Stories.
            return WidgetSourceEntity(
                id: id,
                name: name,
                favicon: id.hasPrefix("feed:") ? catalog.favicon(for: String(id.dropFirst(5))) : nil,
                isTeamFolder: isTeamFolder
            )
        }
    }

    func defaultResult() async -> WidgetSourceEntity? { .all }

    func suggestedEntities() async throws -> Result {
        let catalog = await WidgetSourceCatalog.loadForPicker(defaults: UserDefaults(suiteName: WidgetSourceCatalog.group)) {
            await WidgetSourceCatalog.refresh(includeFavicons: false)
        }
        return collection(catalog: catalog)
    }
    func entities(matching string: String) async throws -> Result {
        let catalog = await WidgetSourceCatalog.loadForPicker(defaults: UserDefaults(suiteName: WidgetSourceCatalog.group)) {
            await WidgetSourceCatalog.refresh(includeFavicons: false)
        }
        return collection(catalog: catalog, matching: string)
    }

    private func collection(catalog: WidgetSourceCatalog, matching search: String = "") -> Result {
        let matches: (String) -> Bool = { search.isEmpty || $0.localizedStandardContains(search) }
        let builtIns = WidgetSourceEntity.builtIns.filter {
            $0.builtInTitle.map { matches(String(localized: $0)) } ?? false
        }
        let teamFolders = catalog.teamFolderNames.filter { name in
            matches(name) || (catalog.teamFolderTitle(for: "folder:" + name).map(matches) ?? false)
        }.map {
            WidgetSourceEntity(id: "folder:" + $0, name: $0, isTeamFolder: true)
        }
        let folders = catalog.personalFolderNames.filter(matches).map {
            WidgetSourceEntity(id: "folder:" + $0, name: $0, isTeamFolder: false)
        }
        let sites = catalog.pickerSites(matching: search).map {
            WidgetSourceEntity(id: "feed:" + $0.id, name: $0.name, favicon: $0.favicon)
        }
        var sections: [IntentItemSection<WidgetSourceEntity>] = [
            IntentItemSection(items: builtIns.map { IntentItem($0) })
        ]
        // WidgetConfiguration.swift groups team folders right after built-ins and excludes them from personal Folders.
        if !teamFolders.isEmpty {
            sections.append(IntentItemSection(LocalizedStringResource("Team Folders"), items: teamFolders))
        }
        sections.append(IntentItemSection(LocalizedStringResource("Folders"), items: folders))
        sections.append(IntentItemSection(LocalizedStringResource("Sites"), items: sites))
        return Result(sections: sections)
    }
}
