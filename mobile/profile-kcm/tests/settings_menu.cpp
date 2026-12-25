// Exercise the same native KServiceGroup menu traversal and platform filter
// that Plasma Mobile Folio's ApplicationListModel uses on a logged-in phone.
#include <KConfigGroup>
#include <KService>
#include <KServiceGroup>
#include <KSharedConfig>
#include <QCoreApplication>
#include <QDebug>
#include <QSet>
#include <QStringList>

static void collect(const KServiceGroup::Ptr &group, const QStringList &blacklist, QSet<QString> &visible)
{
    if (!group) {
        return;
    }
    for (const auto &item : group->entries(true, true)) {
        if (item->isType(KST_KService)) {
            const KService::Ptr service(static_cast<KService *>(item.data()));
            if (service->showOnCurrentPlatform() && !blacklist.contains(service->desktopEntryName())) {
                visible.insert(service->storageId());
            }
        } else if (item->isType(KST_KServiceGroup)) {
            collect(KServiceGroup::Ptr(static_cast<KServiceGroup *>(item.data())), blacklist, visible);
        }
    }
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const auto config = KSharedConfig::openConfig(QStringLiteral("applications-blacklistrc"));
    const auto group = config->group(QStringLiteral("Applications"));
    const auto blacklist = group.readEntry("blacklist", QStringList());
    QSet<QString> visible;
    collect(KServiceGroup::root(), blacklist, visible);

    // Check the mobile entries even when the caller deliberately seeds
    // a visible desktop launcher for the before/after regression.
    const QStringList required = {QStringLiteral("org.kde.mobile.plasmasettings.desktop"),
                                  QStringLiteral("org.kde.angelfish.desktop"),
                                  QStringLiteral("ch.spacefun.tuxupdate.desktop")};
    for (const auto &id : required) {
        if (!visible.contains(id)) {
            qCritical() << "Expected application is missing from native Folio menu:" << id;
            return 2;
        }
    }
    const QStringList desktopIds = {QStringLiteral("systemsettings.desktop"),
                                    QStringLiteral("kdesystemsettings.desktop"),
                                    QStringLiteral("systemsettings6.desktop"),
                                    QStringLiteral("org.kde.systemsettings.desktop"),
                                    QStringLiteral("org.kde.systemsettings6.desktop")};
    for (const auto &id : desktopIds) {
        if (visible.contains(id)) {
            qInfo() << "Required mobile Settings, Angelfish and Tuxupdate are visible.";
            qCritical() << "Desktop System Settings is still visible in the native Folio menu:" << id;
            return 1;
        }
    }
    qInfo() << "Native Folio menu contains" << visible.size()
            << "entries; mobile Settings, Angelfish and Tuxupdate visible; no desktop Settings.";
    return 0;
}
