// SPDX-License-Identifier: GPL-2.0-or-later
// QEMU-only probe of the installed KCM and actual systemd-homed account.
#include <KPluginFactory>
#include <KPluginMetaData>
#include <KQuickConfigModule>
#include <QGuiApplication>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QMetaObject>
#include <QThread>
#include <QTextStream>
#include <QIODevice>
#include <QVariantList>
#include <QUrl>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>

static void require(bool condition, const char *stage) {
    if (!condition) {
        std::fprintf(stderr, "QA_FAIL_PROFILE_%s\n", stage);
        std::exit(1);
    }
}
static void waitFor(QObject *module, const char *stage, bool success = true) {
    QElapsedTimer timer;
    timer.start();
    while (module->property("busy").toBool() && timer.elapsed() < 230000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 100);
        QThread::msleep(25);
    }
    require(!module->property("busy").toBool(), stage);
    const auto error = module->property("error").toString();
    if (!error.isEmpty()) std::fprintf(stderr, "Profile stage %s: %s\n", stage, qPrintable(error));
    require(error.isEmpty() == success, stage);
}
static QVariantMap account(QObject *module) {
    const auto list = module->property("users").toList();
    require(list.size() == 1, "SINGLE_OWNER");
    return list.first().toMap();
}
int main(int argc, char **argv) {
    QGuiApplication app(argc, argv);
    require(getuid() != 0, "NON_ROOT");
    auto result = KPluginFactory::instantiatePlugin<KQuickConfigModule>(
        KPluginMetaData(QStringLiteral("/usr/lib/aarch64-linux-gnu/qt6/plugins/plasma/kcms/systemsettings/kcm_tuxphone_profile.so")));
    QObject *module = result.plugin;
    require(module, "LOAD");
    waitFor(module, "LIST");
    const auto owner = account(module).value(QStringLiteral("name")).toString();
    require(owner == QStringLiteral("user"), "FIXED_OWNER");
    require(module->metaObject()->indexOfMethod("add(QString,QString,QString,bool)") < 0 &&
            module->metaObject()->indexOfMethod("erase(QString)") < 0, "NO_MULTIPLE_ACCOUNTS");
    QTextStream in(stdin, QIODevice::ReadOnly);
    const auto oldPin = in.readLine(), wrongPin = in.readLine(), newPin = in.readLine();
    require(oldPin.size()==4 && wrongPin.size()==4 && newPin.size()==4 &&
            oldPin!=newPin && wrongPin!=oldPin, "INPUT");
    // A metadata-only request must still be restricted to this owner.
    require(QMetaObject::invokeMethod(module, "name", Q_ARG(QString,QStringLiteral("root")),
        Q_ARG(QString,QStringLiteral("Not the owner"))), "INVOKE_OTHER_USER");
    waitFor(module,"OTHER_USER",false);
    require(module->property("error").toString()==QStringLiteral("denied"), "OTHER_USER_REASON");
    const auto avatars = module->property("avatars").toList();
    require(!avatars.isEmpty(), "PLASMA_PICTURES");
    require(QMetaObject::invokeMethod(module, "avatar", Q_ARG(QString,owner),
        Q_ARG(QUrl,avatars.last().toUrl())), "INVOKE_AVATAR");
    waitFor(module,"AVATAR_WITHOUT_PIN");
    require(!account(module).value(QStringLiteral("avatar")).toUrl().isEmpty(), "AVATAR_CACHE");
    require(QMetaObject::invokeMethod(module, "name", Q_ARG(QString,owner),
        Q_ARG(QString,QStringLiteral("Tuxphone QA"))), "INVOKE_NAME");
    waitFor(module,"NAME_WITHOUT_PIN");
    require(account(module).value(QStringLiteral("realName")).toString()==QStringLiteral("Tuxphone QA") &&
            account(module).value(QStringLiteral("name")).toString()==owner &&
            !account(module).value(QStringLiteral("avatar")).toUrl().isEmpty(), "NAME_AND_AVATAR");
    require(QMetaObject::invokeMethod(module, "password", Q_ARG(QString,owner),
        Q_ARG(QString,wrongPin), Q_ARG(QString,newPin)), "INVOKE_WRONG_PIN");
    waitFor(module,"WRONG_PIN",false);
    require(module->property("error").toString()==QStringLiteral("password"), "WRONG_PIN_REASON");
    require(QMetaObject::invokeMethod(module, "password", Q_ARG(QString,owner),
        Q_ARG(QString,oldPin), Q_ARG(QString,newPin)), "INVOKE_PIN");
    waitFor(module,"PIN");
    require(!account(module).value(QStringLiteral("avatar")).toUrl().isEmpty(), "PIN_PRESERVES_AVATAR");
    std::fprintf(stderr, "QA_PROFILE_LIFECYCLE_OK\n");
    return 0;
}
