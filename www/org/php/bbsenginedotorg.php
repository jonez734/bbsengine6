<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("database.php");
require_once("libmember.php");
require_once("engine.php");

/**
 * @since 20110621
 */
/*
function buildpath($path)
{
  $path = str_replace("-", "_", $path);
  
  logentry("buildpath.10: path={$path}");
  return $path;
}
*/
/**
 * @since 20110622
 */
function categoryexists($path)
{
  if (!is_string($path) || strlen($path) > 512) {
    return false;
  }
  $path = trim($path);
  if ($path === "top") {
    return true;
  }
  try {
    $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    $stmt = $pdo->prepare("SELECT 1 FROM category WHERE path = :path");
    $stmt->execute([":path" => $path]);
    return $stmt->fetchColumn() !== false;
  } catch (\Throwable $e) {
    \bbsengine6\util\logentry("categoryexists: database lookup failed");
    return false;
  }
}

/**
 * @since 20110621
 */
function getcategorywithpath($path)
{
  if (!is_string($path) || strlen($path) > 512) {
    return false;
  }
  $path = str_replace("-", "_", trim($path));
  try {
    $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    $stmt = $pdo->prepare("SELECT * FROM category WHERE path = :path");
    $stmt->execute([":path" => $path]);
    return $stmt->fetch(\PDO::FETCH_ASSOC) ?: false;
  } catch (\Throwable $e) {
    \bbsengine6\util\logentry("getcategorywithpath: database lookup failed");
    return false;
  }
}

/**
 * function to build a suitable path part for the location bar
 * @since 20100630
 * @author Zoid Technologies
 */
/*
function buildname($name)
{
  $name = strtolower($name);
  // replace anything that is not a-z0-9 with -
  $name = preg_replace("@[^a-z0-9\/_]@","-", $name);
  // replace 2 or more - with single -
  $name = preg_replace("@[-]{2,}@", "-", $name);
  // remove a - at start or end 
  $name = preg_replace("@-$@", "", $name);
  $name = preg_replace("@^-@", "", $name);
  
  return $name;
}
*/
function buildprofilefieldset(&$form)
{
    $fieldset = $form->addElement("fieldset");
    $fieldset->setLabel("Account information");
    $email = $fieldset->addElement("text", "emailaddress");
    $email->setLabel("E-Mail address");
    $email->addRule("required", "E-mail address is a required field");
    $email->addRule("email", "Enter a valid e-mail address");
    $password = $fieldset->addElement("password", "password");
    $password->setLabel("Password");
    $password->addRule("required", "Password is a required field");
    $fieldset->addElement("text", "fullname")->setLabel("Full Name");
}

function buildname($name): string
{
  if (!is_string($name)) {
    return "";
  }
  $name = strtolower(trim($name));
  $name = preg_replace('/[^a-z0-9]+/', '-', $name) ?? "";
  return trim($name, "-");
}

/**
 * process an uploaded file
 *
 * rewritten based on rbr's register.php 2010-10-20
 *
 * @since 20100730
 * @author Zoid Technologies
 */
/*
function processupload($form, $elementname, $destination)
{
  if ($form->elementExists($elementname))
  {
    $element = $form->getElement($elementname);
    if (PEAR::isError($element))
    {
      logentry("processupload.10: " . $element->toString());
      return PEAR::raiseError("Form Error (code: processupload.10)");
    }

//    var_export($element);
//    exit;
    if ($element->isUploadedFile())
    {
      logentry("processupload.20");
      // FIX: possible collision here. check to see if the filename exists already and pick another one if it does.
      $value = $element->getValue();
      logentry("processupload.30: value=".var_export($value, True));
      $filename = buildname(rand(1,999).trim($value["name"]));
      logentry("processupload.40: filename=".var_export($filename, true)." destination=".var_export($destination, true));
      $res = $element->moveUploadedFile($destination, $filename);
      if ($res == False)
      {
        logentry("processupload.50: move of {$elementname} failed");
        return PEAR::raiseError("System Error (code: processupload.50)");
      }
      return $filename;
    }
  }

  return null;
}
*/
/**
 * @since 20110720
 */
function insertpost($post)
{
  $rec = array();
}

/**
 * @since 20110721
 */
function getpost($id)
{
  if (!is_int($id) || $id < 1) {
    return false;
  }
  try {
    $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    $stmt = $pdo->prepare("SELECT * FROM post WHERE id = :id");
    $stmt->execute([":id" => $id]);
    $post = $stmt->fetch(\PDO::FETCH_ASSOC);
    if ($post === false) {
      return false;
    }
    $post["membersonly"] = \bbsengine6\util\toboolean($post["membersonly"] ?? false);
    return $post;
  } catch (\Throwable $e) {
    \bbsengine6\util\logentry("getpost: database lookup failed");
    return false;
  }
}

/** Resolve the authenticated bbsengine6 account to the legacy org member row. */
function getcurrentorgmemberid(): ?int
{
  $moniker = \bbsengine6\member\lib\getcurrentmoniker();
  if (!is_string($moniker) || $moniker === "") {
    return null;
  }
  try {
    $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    $stmt = $pdo->prepare(
      "SELECT legacy.id FROM member AS legacy " .
      "JOIN engine.member AS current_member " .
      "ON lower(btrim(current_member.email)) = lower(btrim(legacy.emailaddress)) " .
      "WHERE current_member.moniker = :moniker ORDER BY legacy.id LIMIT 2"
    );
    $stmt->execute([":moniker" => $moniker]);
    $rows = $stmt->fetchAll(\PDO::FETCH_COLUMN);
    if (count($rows) !== 1 || !is_numeric($rows[0])) {
      return null;
    }
    return (int)$rows[0];
  } catch (\Throwable $e) {
    \bbsengine6\util\logentry("getcurrentorgmemberid: account mapping lookup failed");
    return null;
  }
}

function accesspost($op, $post=null, $uid=null)
{
  if (!in_array($op, ["add", "view", "edit", "delete"], true)) {
    return false;
  }
  $currentId = \bbsengine6\member\lib\getcurrentid();
  if ($uid !== null && (string)$uid !== (string)$currentId) {
    return false;
  }
  $admin = \bbsengine6\member\lib\checkflag("SYSOP")
        || \bbsengine6\member\lib\checkflag("ADMIN");
  if (in_array($op, ["add", "edit", "delete"], true)) {
    return $admin === true;
  }
  if (!is_array($post)) {
    return false;
  }
  if (!\bbsengine6\util\toboolean($post["approved"] ?? false) && $admin !== true) {
    return false;
  }
  if (!\bbsengine6\util\toboolean($post["membersonly"] ?? false)) {
    return true;
  }
  return $admin === true || \bbsengine6\member\lib\checkflag("MEMBER") === true;
}

function accessfile($op, $file=null, $uid=null)
{
  if ($op !== "download" || !is_array($file) || !is_string($file["filepath"] ?? null)) {
    return false;
  }
  $admin = \bbsengine6\member\lib\checkflag("SYSOP")
        || \bbsengine6\member\lib\checkflag("ADMIN");
  $hidden = \bbsengine6\util\toboolean($file["hidden"] ?? false);
  if ($hidden) {
    return $admin === true;
  }
  return str_starts_with($file["filepath"], "bbsengine/")
      || str_starts_with($file["filepath"], "bbsengine3/")
      || str_starts_with($file["filepath"], "bbsengine6/");
}

/** 
 * @since 20140710 — legacy local getsmarty() wrapper removed when
 * bbsengine6\getsmarty() became canonical. The wrapper did
 *   $options["templatedir"] = array(SMARTYTEMPLATESDIR);
 * which wrapped an already-array constant inside another array
 * (array-of-array). Smarty's setTemplateDir() flattened that to
 * a single-entry list whose only entry was itself an array of
 * paths, silently dropping template resolution. Callers updated
 * to \bbsengine6\getsmarty() directly.
 */

function buildsidebarmenu()
{
  return [];
}

?>
