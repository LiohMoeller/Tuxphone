// SPDX-License-Identifier: GPL-2.0-or-later
#include <KQuickConfigModule>
#include <KPluginFactory>
#include <QFutureWatcher>
#include <QElapsedTimer>
#include <QThread>
#include <algorithm>
#include <QtConcurrentRun>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QTemporaryFile>
#include <QUrl>
#include <QVariantList>
#include <systemd/sd-bus.h>
#include <unistd.h>
#include <cstring>
#include <memory>
#include <functional>
#include <QImage>
#include <QDebug>

namespace {
constexpr auto service = "org.freedesktop.home1";
constexpr auto path = "/org/freedesktop/home1";
constexpr auto iface = "org.freedesktop.home1.Manager";
using Bus = std::unique_ptr<sd_bus, decltype(&sd_bus_flush_close_unref)>;
using Message = std::unique_ptr<sd_bus_message, decltype(&sd_bus_message_unref)>;
struct Result { QString error; QVariantList users; };
QString json(const QJsonObject &obj) { return QString::fromUtf8(QJsonDocument(obj).toJson(QJsonDocument::Compact)); }
// A home1 D-Bus secret is the inner object. homectl --identity uses a full record.
QJsonObject passwordSecret(const QString &password) {
    return {{QStringLiteral("password"), QJsonArray{password}}};
}
// Keep the same PIN format as the first-run greeter and owner bootstrap.
bool validName(const QString &name) {
    return QRegularExpression(QStringLiteral("^[a-z][a-z0-9]{1,23}$")).match(name).hasMatch();
}
bool validPin(const QString &pin) {
    return QRegularExpression(QStringLiteral("^[0-9]{4,16}$")).match(pin).hasMatch();
}
QString ownerName() {
    QFile marker(QStringLiteral("/var/lib/tuxphone/owner"));
    if (!marker.open(QIODevice::ReadOnly)) return {};
    return QString::fromUtf8(marker.read(128)).trimmed();
}
Bus bus() {
    sd_bus *raw=nullptr;
    if (sd_bus_open_system(&raw) < 0) raw=nullptr;
    return Bus(raw, sd_bus_flush_close_unref);
}
Message request(sd_bus *b, const char *method, bool interactive) {
    sd_bus_message *raw=nullptr;
    if (b && sd_bus_message_new_method_call(b,&raw,service,path,iface,method)>=0) {
        if (sd_bus_message_sensitive(raw)<0 ||
            sd_bus_message_set_allow_interactive_authorization(raw,interactive)<0) {
            sd_bus_message_unref(raw);
            raw=nullptr;
        }
    }
    return Message(raw,sd_bus_message_unref);
}
QString call(sd_bus *b, sd_bus_message *m, sd_bus_message **reply=nullptr) {
    if (!m) return QStringLiteral("connection");
    sd_bus_error error=SD_BUS_ERROR_NULL;
    int r=sd_bus_call(b,m,180ULL*1000000,&error,reply);
    // Never display raw daemon text: it may contain account record data.
    QString name=QString::fromUtf8(error.name ? error.name : "");
    // Distinguish homed's pre-worker rejection from an EBUSY returned by a
    // worker. Only the former is known not to have started the requested
    // operation. Classify the upstream message, never log its contents.
    const bool pending = name == QStringLiteral("org.freedesktop.home1.HomeBusy") &&
        QRegularExpression(QStringLiteral("^An operation on home [a-z][a-z0-9]{1,23} is currently being executed\\.$"))
            .match(QString::fromUtf8(error.message ? error.message : "")).hasMatch();
    sd_bus_error_free(&error);
    if (r>=0) return {};
    // Only the validated D-Bus error name and errno, never a raw daemon
    // message or account record, are safe to use in diagnostics.
    if (QRegularExpression(QStringLiteral("^[A-Za-z0-9_.]{1,160}$")).match(name).hasMatch())
        qWarning().noquote() << "Tuxphone home1" << sd_bus_message_get_member(m) << "failed:" << name << "errno" << -r;
    else
        qWarning() << "Tuxphone home1 call failed; errno" << -r;
    if (name == QStringLiteral("org.freedesktop.home1.HomeBusy")) {
        qWarning() << "Tuxphone home1 busy before operation:" << pending;
        return pending ? QStringLiteral("pending") : QStringLiteral("busy");
    }
    if (name.contains(QStringLiteral("LowPasswordQuality"))) return QStringLiteral("quality");
    if (name.contains(QStringLiteral("BadPassword"))) return QStringLiteral("password");
    if (name.contains(QStringLiteral("AccessDenied")) || name.contains(QStringLiteral("InteractiveAuthorizationRequired")))
        return QStringLiteral("denied");
    return QStringLiteral("operation");
}
Result list() {
    auto b=bus(); auto m=request(b.get(),"ListHomes",false);
    sd_bus_message *raw=nullptr;
    auto error=call(b.get(),m.get(),&raw);
    Message reply(raw,sd_bus_message_unref);
    if (!error.isEmpty()) return {error,{}};
    QVariantList users;
    if (sd_bus_message_enter_container(raw,'a',"(susussso)")<0) return {QStringLiteral("operation"),{}};
    const char *name,*state,*real,*home,*shell,*object;
    uint32_t uid,gid;
    int r;
    while ((r=sd_bus_message_read(raw,"(susussso)",&name,&uid,&state,&gid,&real,&home,&shell,&object))>0) {
        const auto user=QString::fromUtf8(name);
        if (!validName(user) || user != ownerName() || uid != getuid()) continue;
        const auto avatar=QStringLiteral("/var/cache/systemd/home/")+user+QStringLiteral("/avatar");
        users.append(QVariantMap{{QStringLiteral("name"),user},{QStringLiteral("realName"),QString::fromUtf8(real)},
            {QStringLiteral("own"),true},
            {QStringLiteral("avatar"),QFileInfo::exists(avatar)?QUrl::fromLocalFile(avatar):QUrl()}});
    }
    return r<0 ? Result{QStringLiteral("operation"),{}} : Result{{},users};
}
QString changePassword(const QString &name,const QString &old,const QString &next) {
    if (!validName(name) || !validPin(old) || !validPin(next) || old == next) return QStringLiteral("invalid");
    const auto homes=list();
    if (!homes.error.isEmpty()) return homes.error;
    if (homes.users.size()!=1 || homes.users.first().toMap().value(QStringLiteral("name")).toString()!=name)
        return QStringLiteral("denied");
    // An immediately following call can collide with another in-progress
    // operation: systemd replies to the previous operation before updating
    // the home state. Retry only its explicit pre-worker HomeBusy response.
    // Never retry BadPassword, a worker failure, or an ambiguous timeout.
    QElapsedTimer elapsed;
    elapsed.start();
    unsigned long delay=250;
    for (;;) {
        auto b=bus(); auto m=request(b.get(),"ChangePasswordHome",true);
        auto a=json(passwordSecret(next)).toUtf8(), c=json(passwordSecret(old)).toUtf8();
        int r=m?sd_bus_message_append(m.get(),"sss",name.toUtf8().constData(),a.constData(),c.constData()):-1;
        explicit_bzero(a.data(),a.size()); explicit_bzero(c.data(),c.size());
        if (r<0) return QStringLiteral("connection");
        const auto result=call(b.get(),m.get());
        if (result!=QStringLiteral("pending")) return result;
        const auto remaining=30000-elapsed.elapsed();
        if (remaining<=0) return QStringLiteral("busy");
        QThread::msleep(std::min<unsigned long>(delay,static_cast<unsigned long>(remaining)));
        delay=std::min<unsigned long>(delay*2,2000);
    }
}
QString updateProfile(const QString &name,const QUrl &url,const QString &real,const QString &password) {
    if (!validName(name)||!validPin(password)) return QStringLiteral("invalid");
    const bool changeAvatar=!url.isEmpty();
    if (changeAvatar && !url.isLocalFile()) return QStringLiteral("invalid");
    if (!changeAvatar && (real.trimmed().size()<2 || real.trimmed().size()>80 ||
        real.contains(QRegularExpression(QStringLiteral("[\\x00-\\x1f\\x7f]"))))) return QStringLiteral("invalid");
    const auto homes=list();
    if (!homes.error.isEmpty()) return homes.error;
    if (homes.users.size()!=1 || homes.users.first().toMap().value(QStringLiteral("name")).toString()!=name)
        return QStringLiteral("denied");
    QTemporaryFile png(QDir::tempPath()+QStringLiteral("/tuxphone-avatar-XXXXXX"));
    if (changeAvatar) {
        QImageReader reader(url.toLocalFile());
        const auto size=reader.size();
        if (!size.isValid() || size.width()>8192 || size.height()>8192 || QFileInfo(url.toLocalFile()).size()>32*1024*1024)
            return QStringLiteral("image");
        reader.setAutoTransform(true);
        reader.setScaledSize(size.scaled(256,256,Qt::KeepAspectRatio));
        auto image=reader.read();
        if (image.isNull() || !png.open() || !image.save(&png,"PNG") || !png.flush())
            return QStringLiteral("image");
    }
    // homectl owns merging the blob directory, signing and synchronizing the
    // underlying home. Supply the password only on a private stdin pipe.
    auto b=bus(); auto m=request(b.get(),"GetUserRecordByName",false);
    if (!m || sd_bus_message_append(m.get(),"s",name.toUtf8().constData())<0) return QStringLiteral("connection");
    sd_bus_message *raw=nullptr; auto error=call(b.get(),m.get(),&raw);
    Message reply(raw,sd_bus_message_unref);
    if (!error.isEmpty()) return error;
    const char *data,*object; int incomplete;
    if (sd_bus_message_read(raw,"sbo",&data,&incomplete,&object)<0 || incomplete) return QStringLiteral("denied");
    auto doc=QJsonDocument::fromJson(QByteArray(data));
    if (!doc.isObject()) return QStringLiteral("operation");
    auto record=doc.object();
    if (record.value(QStringLiteral("userName")).toString()!=name) return QStringLiteral("denied");
    for (auto key:{"binding","status","signature","blobManifest","lastChangeUSec","secret"})
        record.remove(QString::fromLatin1(key));
    record.insert(QStringLiteral("secret"),passwordSecret(password));
    if (!changeAvatar) record.insert(QStringLiteral("realName"),real.trimmed());
    QProcess proc;
    // No password on the command line, environment, or in a temporary file.
    proc.setStandardOutputFile(QProcess::nullDevice());
    proc.setStandardErrorFile(QProcess::nullDevice());
    QStringList args{QStringLiteral("--identity=-")};
    if (changeAvatar) args << QStringLiteral("--avatar=")+png.fileName();
    args << QStringLiteral("update") << name;
    proc.start(QStringLiteral("/usr/bin/homectl"),args);
    if (!proc.waitForStarted(5000)) return QStringLiteral("operation");
    QByteArray input=json(record).toUtf8();
    proc.write(input); proc.closeWriteChannel();
    explicit_bzero(input.data(),input.size());
    if (!proc.waitForFinished(180000)) {proc.kill();proc.waitForFinished();return QStringLiteral("operation");}
    if (proc.exitStatus()!=QProcess::NormalExit || proc.exitCode()!=0) return QStringLiteral("operation");
    if (!changeAvatar) return {};
    // The greeter reads the portable homed blob. Synchronize the public
    // AccountsService cache for the native Plasma lock screen as well.
    const auto avatarPath=QStringLiteral("/var/cache/systemd/home/")+name+QStringLiteral("/avatar");
    if (!QFileInfo::exists(avatarPath)) return QStringLiteral("avatarSync");
    sd_bus_message *findRaw=nullptr;
    if (sd_bus_message_new_method_call(b.get(),&findRaw,"org.freedesktop.Accounts","/org/freedesktop/Accounts",
                                       "org.freedesktop.Accounts","FindUserByName")<0)
        return QStringLiteral("avatarSync");
    Message find(findRaw,sd_bus_message_unref);
    if (sd_bus_message_append(find.get(),"s",name.toUtf8().constData())<0) return QStringLiteral("avatarSync");
    sd_bus_message *userRaw=nullptr;
    if (!call(b.get(),find.get(),&userRaw).isEmpty()) return QStringLiteral("avatarSync");
    Message user(userRaw,sd_bus_message_unref);
    const char *userPath=nullptr;
    if (sd_bus_message_read(user.get(),"o",&userPath)<0) return QStringLiteral("avatarSync");
    sd_bus_message *setRaw=nullptr;
    if (sd_bus_message_new_method_call(b.get(),&setRaw,"org.freedesktop.Accounts",userPath,
                                       "org.freedesktop.Accounts.User","SetIconFile")<0)
        return QStringLiteral("avatarSync");
    Message set(setRaw,sd_bus_message_unref);
    if (sd_bus_message_set_allow_interactive_authorization(set.get(),true)<0 ||
        sd_bus_message_append(set.get(),"s",avatarPath.toUtf8().constData())<0 ||
        !call(b.get(),set.get()).isEmpty()) return QStringLiteral("avatarSync");
    return {};
}
}

class Users : public KQuickConfigModule {
    Q_OBJECT
    Q_PROPERTY(QVariantList users READ users NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY changed)
    Q_PROPERTY(QString error READ error NOTIFY changed)
    Q_PROPERTY(QVariantList avatars READ avatars CONSTANT)
public:
    Users(QObject *parent,const KPluginMetaData &data):KQuickConfigModule(parent,data) {
        setButtons({});
        connect(&watcher,&QFutureWatcher<Result>::finished,this,[this] {
            auto result=watcher.result(); m_error=result.error; if(m_error.isEmpty()||m_error==QStringLiteral("avatarSync"))m_users=result.users;
            m_busy=false; Q_EMIT changed();
        });
        refresh();
    }
    QVariantList users() const {return m_users;}
    bool busy() const {return m_busy;}
    QString error() const {return m_error;}
    QVariantList avatars() const {
        QVariantList result;
        for (auto dir : {QStringLiteral("/usr/share/plasma/avatars"),QStringLiteral("/usr/share/pixmaps/faces"),QStringLiteral("/usr/share/sddm/faces")}) {
            QDirIterator it(dir,{QStringLiteral("*.png"),QStringLiteral("*.jpg"),QStringLiteral("*.jpeg"),QStringLiteral("*.webp")},
                           QDir::Files|QDir::Readable,QDirIterator::Subdirectories);
            while (it.hasNext()) result.append(QUrl::fromLocalFile(it.next()));
        }
        return result;
    }
    Q_INVOKABLE void refresh() { start([] {return list();}); }
    Q_INVOKABLE void password(const QString &n,const QString &old,const QString &p) { change([=]{return changePassword(n,old,p);}); }
    Q_INVOKABLE void name(const QString &n,const QString &real,const QString &pin) {change([=]{return updateProfile(n,QUrl(),real,pin);});}
    Q_INVOKABLE void avatar(const QString &n,const QUrl &url,const QString &password) {change([=]{return updateProfile(n,url,QString(),password);});}
Q_SIGNALS:
    void changed();
private:
    void start(std::function<Result()> fn) {
        if(m_busy)return;
        m_busy=true; m_error.clear(); Q_EMIT changed();
        watcher.setFuture(QtConcurrent::run(std::move(fn)));
    }
    void change(std::function<QString()> fn) {
        start([fn=std::move(fn)] {
            auto error=fn();
            if (error.isEmpty()) return list();
            if (error==QStringLiteral("avatarSync")) { auto result=list(); if(result.error.isEmpty())result.error=error; return result; }
            return Result{error,{}};
        });
    }
    QFutureWatcher<Result> watcher;
    QVariantList m_users;
    bool m_busy=false;
    QString m_error;
};
K_PLUGIN_CLASS_WITH_JSON(Users,"kcm_tuxphone_profile.json")
#include "users.moc"
