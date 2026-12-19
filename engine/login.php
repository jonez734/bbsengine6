<?php
/**
 * login.php - Member authentication
 *
 * @copyright (c) 2007-2024 {@link https://zoidtechnologies.com/ zoidtechnologies.com} all rights reserved
 * @package bbsengine6
 */

require_once("/srv/www/bbsengine6/php/bootstrap.php");

require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("libmember.php");

use bbsengine6\util\logentry;
use bbsengine6\member\lib as memberlib;

function login_find_member($login, $password): ?array
{
    if (!is_string($login) || !is_string($password)
        || trim($login) === "" || strlen($login) > 255 || strlen($password) > 4096) {
        return null;
    }
    $login = trim($login);

    try {
        $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
        $stmt = $pdo->prepare(
            "SELECT * FROM engine.member WHERE loginid = :loginid " .
            "OR lower(moniker) = lower(:moniker) OR lower(email) = lower(:email)"
        );
        $stmt->execute([":loginid" => $login, ":moniker" => $login, ":email" => $login]);
        $matches = $stmt->fetchAll(\PDO::FETCH_ASSOC);
        if (count($matches) !== 1) {
            return null;
        }

        $member = $matches[0];
        $moniker = $member["moniker"] ?? null;
        if (!is_string($moniker) || $moniker === ""
            || memberlib\checkpassword($password, $moniker) !== true
            || memberlib\approved($moniker) !== true
            || memberlib\checkflag("EMAILVERIFIED", $moniker) !== true) {
            return null;
        }
        return $member;
    } catch (\Throwable $e) {
        logentry("login: credential verification failed");
        return null;
    }
}

function login_checklogin(array $args): bool
{
    logentry("login.checklogin: validating submitted credentials");
    return login_find_member($args["login"] ?? null, $args["password"] ?? null) !== null;
}

function login_rotate_session_id(): bool
{
    $previousAuth = [];
    foreach (["currentmoniker", "currentmemberid"] as $key) {
        if (array_key_exists($key, $_SESSION)) {
            $previousAuth[$key] = $_SESSION[$key];
        }
    }

    // Keep the old record until normal expiry, but ensure it cannot retain
    // authentication if this login replaces an already-authenticated session.
    unset($_SESSION["currentmoniker"], $_SESSION["currentmemberid"]);
    if (!session_regenerate_id(false)) {
        foreach ($previousAuth as $key => $value) {
            $_SESSION[$key] = $value;
        }
        logentry("login: failed to rotate session ID after authentication");
        return false;
    }

    return true;
}

function login_validate(array $values): bool
{
    $member = login_find_member($values["login"] ?? null, $values["password"] ?? null);
    if ($member === null) {
        return false;
    }
    $moniker = $member["moniker"];

    if (!login_rotate_session_id()) {
        return false;
    }

    memberlib\setcurrentmoniker($moniker);
    if (isset($member["id"]) && is_numeric($member["id"])) {
        memberlib\setcurrentid((int)$member["id"]);
    } else {
        unset($_SESSION["currentmemberid"]);
    }

    if (memberlib\setflag("AUTHENTICATED", true, $moniker) !== true) {
        unset($_SESSION["currentmoniker"], $_SESSION["currentmemberid"]);
        return false;
    }
    if (memberlib\updatelastlogin($moniker) !== true) {
        memberlib\setflag("AUTHENTICATED", false, $moniker);
        unset($_SESSION["currentmoniker"], $_SESSION["currentmemberid"]);
        return false;
    }

    \bbsengine6\page\redirect("OK -- logged in");
    logentry("login: success for moniker=" . var_export($moniker, true));
    return true;
}

function login_buildloginfieldset(object $form): void
{
    $fieldset = $form->addElement("fieldset");
    $fieldset->setLabel("authenticate");

    $loginField = $fieldset->addElement("text", "login");
    $loginField->setLabel("Moniker");
    $loginField->setAttribute("maxlength", "255");
    $loginField->addRule("required", "'Moniker' is a required field");

    $password = $fieldset->addElement("password", "password");
    $password->setLabel("Password");
    $password->setAttribute("maxlength", "4096");
    $password->addRule("required", "'Password' is a required field");
    
    $fieldset->addRule("callback", "'Moniker' or 'Password' incorrect.", "login_checklogin");
}

function login_run(array $args = []): bool
{
    \bbsengine6\session\start();
    
    \bbsengine6\setcurrentsite("engine");
    \bbsengine6\setcurrentaction("login");

    $form = \bbsengine6\getquickform("rgs-login", "post", ["action" => "/login"]);
    login_buildloginfieldset($form);

    $actions = $form->addFieldset("actions");
    $group = $actions->addGroup("group")->setSeparator("&nbsp;");
    $group->addElement("submit", "submit", ["value" => "red pill (accept)"]);
    $group->addElement("submit", "cancel", ["value" => "blue pill (decline)"]);

    $const = [];
    $form->addDataSource(new \bbsengine6\Form\DataSource\ArrayDataSource($const));

    if ($form->isSubmitted()
        && (($_SERVER["REQUEST_METHOD"] ?? "") !== "POST"
            || !\bbsengine6\util\csrfCheckRequest())) {
        http_response_code(403);
        \bbsengine6\page\error("Request could not be verified.", 403);
        return false;
    }

    $res = \bbsengine6\handleform($form, "login_validate", "follow the white rabbit...");
    if ($res === true)
    {
        logentry("login.310: handleform(...) returned True");
        return $res;
    }

    $renderer = \bbsengine6\getquickformrenderer();
    $form->render($renderer);

    \bbsengine6\displayform($renderer, "knock, knock, neo...");
    return false;
}

$result = login_run();
if ($result instanceof \PEAR)
{
    logentry("login.400: " . $result->toString());
}
