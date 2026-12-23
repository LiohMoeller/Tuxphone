// SPDX-License-Identifier: GPL-2.0-or-later
#include <KQuickConfigModule>
#include <KPluginFactory>
#include <QDesktopServices>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QUrl>
#include <QDir>
#include <utility>

class Backup : public KQuickConfigModule {
    Q_OBJECT
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(bool interactiveBusy READ interactiveBusy NOTIFY changed)
    Q_PROPERTY(QVariantMap result READ result NOTIFY changed)
    Q_PROPERTY(QString action READ action NOTIFY changed)
public:
    Backup(QObject *parent, const KPluginMetaData &data) : KQuickConfigModule(parent, data) {
        setButtons({});
        connect(&process, &QProcess::readyReadStandardError, this, [this] { process.readAllStandardError(); });
        connect(&process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
            if (error == QProcess::FailedToStart) finish({{QStringLiteral("ok"),false},{QStringLiteral("error"),QStringLiteral("operation")}});
        });
        connect(&process, &QProcess::finished, this, [this](int, QProcess::ExitStatus status) {
            auto doc = QJsonDocument::fromJson(process.readAllStandardOutput());
            if (status != QProcess::NormalExit || !doc.isObject()) {
                finish({{QStringLiteral("ok"),false},{QStringLiteral("error"),QStringLiteral("operation")}});
                return;
            }
            finish(doc.object().toVariantMap());
        });
    }
    bool busy() const { return m_busy; }
    bool interactiveBusy() const {
        return (m_busy && m_action != QStringLiteral("status")) || !m_pendingAction.isEmpty();
    }
    QVariantMap result() const { return m_result; }
    QString action() const { return m_action; }
    Q_INVOKABLE void request(const QString &action, QVariantMap data = {}) {
        if (m_busy) {
            // A periodic read-only status poll must not swallow a tap or shift
            // the controls. Queue one explicit action behind it.
            if (m_action == QStringLiteral("status") && action != m_action && m_pendingAction.isEmpty()) {
                m_pendingAction = action;
                m_pendingData = std::move(data);
                Q_EMIT changed();
            }
            return;
        }
        m_busy = true; m_action = action; m_result.clear(); Q_EMIT changed();
        data.insert(QStringLiteral("action"), action);
        QByteArray bytes = QJsonDocument::fromVariant(data).toJson(QJsonDocument::Compact);
        bytes.append('\n');
        process.start(QStringLiteral("/usr/bin/python3"), {QStringLiteral("-I"), QStringLiteral("/usr/lib/tuxphone/backupctl.py")});
        process.write(bytes);
        process.closeWriteChannel();
        bytes.fill('\0');
    }
    Q_INVOKABLE QString localPath(const QUrl &url) const {
        return url.isLocalFile() ? url.toLocalFile() : QString();
    }
    Q_INVOKABLE void openRecovery(const QString &path) const {
        const auto prefix = QDir::homePath() + QStringLiteral("/Tuxphone-Recovered/");
        if (path.startsWith(prefix) && QDir(path).exists())
            QDesktopServices::openUrl(QUrl::fromLocalFile(path));
    }
Q_SIGNALS:
    void changed();
    void completed();
private:
    void finish(QVariantMap data) {
        if (!m_busy) return;
        m_result = std::move(data); m_busy = false;
        const auto pending = std::exchange(m_pendingAction, QString());
        auto pendingData = std::exchange(m_pendingData, QVariantMap());
        Q_EMIT changed(); Q_EMIT completed();
        if (!pending.isEmpty())
            request(pending, std::move(pendingData));
    }
    QProcess process;
    bool m_busy = false;
    QVariantMap m_result;
    QString m_action;
    QString m_pendingAction;
    QVariantMap m_pendingData;
};
K_PLUGIN_CLASS_WITH_JSON(Backup,"kcm_tuxphone_backup.json")
#include "backup.moc"
