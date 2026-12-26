const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

let rule;
let allowOwner = false, allowVersion = false;
const Result = {YES: 'yes', AUTH_ADMIN: 'auth_admin', AUTH_ADMIN_KEEP: 'auth_admin_keep'};
const polkit = {
    Result,
    addRule: fn => { rule = fn; },
    spawn: args => {
        assert.equal(args[0], "/usr/lib/tuxphone/update_authorization.py");
        return (args[1] === "--local-owner" ? allowOwner : allowVersion) ? "allow\n" : "";
    }
};
vm.runInNewContext(fs.readFileSync(__dirname + "/update.rules", "utf8"), {polkit});
const action = (operation, details = {}) => ({
    id: "org.freedesktop.sysupdate1." + operation,
    lookup: name => ({class:"host", name:"host", version:"20261225220551", ...details})[name]
});
const subject = (props = {}) => ({pid:123, local:true, active:true, user:"user",
    isInGroup: group => group === "sudo", ...props});

assert.equal(rule(action("vacuum"), subject()), Result.YES);
assert.equal(rule(action("update-to-version"), subject()), Result.AUTH_ADMIN_KEEP);
allowVersion = true;
assert.equal(rule(action("update-to-version"), subject()), Result.YES);
assert.equal(rule(action("update-to-version", {version:"latest"}), subject()), Result.AUTH_ADMIN_KEEP);
assert.equal(rule(action("vacuum", {name:"other"}), subject()), undefined);
assert.equal(rule(action("vacuum", {class:"component"}), subject()), undefined);
assert.equal(rule(action("manage-feature"), subject()), undefined);
assert.equal(rule(action("vacuum"), subject({isInGroup:()=>false})), Result.AUTH_ADMIN_KEEP);
const detached = subject({local:false,active:false});
assert.equal(rule(action("vacuum"), detached), Result.AUTH_ADMIN);
assert.equal(rule(action("update-to-version"), detached), Result.AUTH_ADMIN);
allowOwner = true;
assert.equal(rule(action("vacuum"), detached), Result.YES);
assert.equal(rule(action("update-to-version"), detached), Result.YES);
assert.equal(rule(action("vacuum"), subject({local:false,active:false,user:"other"})), Result.AUTH_ADMIN);
allowVersion = false;
assert.equal(rule(action("update-to-version"), detached), Result.AUTH_ADMIN);
console.log("Host Vacuum / forward-update Polkit policy: PASS");
