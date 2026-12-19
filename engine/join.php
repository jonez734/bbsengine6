<?php
/**
 * join.php - bbsengine6 member registration.
 */

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("database.php");
require_once("libmember.php");
require_once("libpassword.php");

use bbsengine6\util\logentry;
use bbsengine6\member\lib as memberlib;

function join_insert(array $values)
{
    $moniker = $values["moniker"] ?? null;
    $email = $values["email"] ?? null;
    $password = $values["password"] ?? null;
    $repeatPassword = $values["repeatpassword"] ?? null;

    if (!is_string($moniker) || !is_string($email) || !is_string($password)
        || !is_string($repeatPassword) || $password === "" || $password !== $repeatPassword) {
        return false;
    }
    if (preg_match('/\A[a-zA-Z0-9_]{1,32}\z/', $moniker) !== 1
        || filter_var($email, FILTER_VALIDATE_EMAIL) === false
        || strlen($email) > 255) {
        return false;
    }
    if (strlen($password) > \bbsengine6\password\BCRYPT_MAX_BYTES) {
        return \PEAR::raiseError("Password must not exceed 72 bytes.");
    }

    try {
        $passwordHash = \bbsengine6\password\hash_password($password);
    } catch (\Throwable $e) {
        logentry("join: password hashing failed");
        return \PEAR::raiseError("Registration could not be completed.");
    }

    $currentMoniker = memberlib\getcurrentmoniker();
    $credits = 42;
    if (memberlib\checkflag("SYSOP") === true && array_key_exists("credits", $values)) {
        $creditValue = filter_var($values["credits"], FILTER_VALIDATE_INT, [
            "options" => ["min_range" => 0, "max_range" => 1000000000],
        ]);
        if ($creditValue === false) {
            return false;
        }
        $credits = $creditValue;
    }

    $pdo = null;
    try {
        $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
        $pdo->beginTransaction();
        $stmt = $pdo->prepare(
            "INSERT INTO engine.__member " .
            "(moniker, email, loginid, password, credits, datecreated, createdbymoniker, dateupdated, updatedbymoniker, refcode) " .
            "VALUES (:moniker, :email, :loginid, :password, :credits, now(), :createdby, now(), :updatedby, :refcode) " .
            "RETURNING moniker"
        );
        $stmt->execute([
            ":moniker" => $moniker,
            ":email" => trim($email),
            ":loginid" => $moniker,
            ":password" => $passwordHash,
            ":credits" => $credits,
            ":createdby" => $currentMoniker,
            ":updatedby" => $currentMoniker,
            ":refcode" => is_string($values["refcode"] ?? null) && $values["refcode"] !== ""
                ? $values["refcode"]
                : null,
        ]);
        if ($stmt->fetchColumn() !== $moniker) {
            throw new \RuntimeException("member insert returned unexpected moniker");
        }
        $pdo->commit();
    } catch (\Throwable $e) {
        if ($pdo instanceof \PDO && $pdo->inTransaction()) {
            $pdo->rollBack();
        }
        logentry("join: member registration failed");
        return \PEAR::raiseError("Registration could not be completed.");
    }

    \bbsengine6\util\actionlog(action: "join", moniker: $moniker);
    \bbsengine6\displaypage([], "thankyouforjoining.tmpl");
    return true;
}

function join_run(array $args = []): bool
{
    \bbsengine6\session\start();
    \bbsengine6\setcurrentsite("rgs");
    \bbsengine6\setcurrentaction("join");

    $form = \bbsengine6\getquickform("rgs-join", "post", ["action" => "/join"]);
    $form->getElement("mode")->setValue("join");
    memberlib\buildfieldset($form);
    \bbsengine6\buildnewpasswordfieldset($form);

    $actions = $form->addFieldset("actions");
    $group = $actions->addGroup("group")->setSeparator("&nbsp;");
    $group->addElement("submit", "submit", ["value" => "apply"]);

    if ($form->isSubmitted()
        && (($_SERVER["REQUEST_METHOD"] ?? "") !== "POST"
            || !\bbsengine6\util\csrfCheckRequest())) {
        http_response_code(403);
        \bbsengine6\page\error("Request could not be verified.", 403);
        return false;
    }

    $result = \bbsengine6\handleform($form, "join_insert");
    if ($result === true) {
        return true;
    }
    if ($result instanceof \PEAR) {
        http_response_code(400);
        \bbsengine6\page\error($result->getMessage(), 400);
        return false;
    }

    $renderer = \bbsengine6\getquickformrenderer();
    $form->render($renderer);
    \bbsengine6\displayform($renderer, "Join bbsengine6");
    return false;
}

$result = join_run();
if ($result instanceof \PEAR) {
    logentry("join.400: " . $result->toString());
}

?>
