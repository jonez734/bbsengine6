<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");

/**
 * handles display of the index page
 *
 * @package bbsengine6
 */

/**
 * application config file
 */
require_once("config.php");
//require_once("bbsenginedotorg.php");
require_once("engine.php");
require_once("database.php");
require_once("session.php");

/**
 * handle display of index page.
 *
 * @package bbsenginedotorg
 */
class index
{
  var $dbh = null;

  function _latestrelease()
  {
    try {
      $stmt = $this->dbh->prepare(
        "SELECT releaseid FROM repo.latestrelease WHERE projectname = :projectname"
      );
      $stmt->execute(["projectname" => CURRENTPROJECTNAME]);
      $releaseId = $stmt->fetchColumn();
      if ($releaseId === false || !is_numeric($releaseId)) {
        return null;
      }

      $stmt = $this->dbh->prepare(
        "SELECT * FROM repo.file AS f WHERE f.releaseid = :releaseid " .
        "AND f.hidden = 'f' ORDER BY f.filepath"
      );
      $stmt->execute(["releaseid" => (int)$releaseId]);
      $files = $stmt->fetchAll(\PDO::FETCH_ASSOC);
      foreach ($files as &$file) {
        $file["name"] = basename((string)$file["filepath"]);
      }
      unset($file);
      return ["files" => $files];
    } catch (\Throwable $e) {
      \bbsengine6\util\logentry("index.latestrelease: lookup failed");
      return null;
    }
  }

  function docsort($a, $b)
  {
    if ($a["updatedepoch"] === $b["updatedepoch"])
    {
      return 0;
    }
    if ($a["updatedepoch"] > $b["updatedepoch"])
    {
      return -1;
    }
    return 1;
  }

  function main()
  {
    $this->dbh = \bbsengine6\database\connect(\config\SYSTEMDSN);

    \bbsengine6\session\start();

    \bbsengine6\setcurrentsite("bbsenginedotorg");
    \bbsengine6\setcurrentpage("index");
    \bbsengine6\setreturnto(\bbsengine6\getcurrenturi());

    $latestrelease = null;

    $tmpl = \bbsengine6\getsmarty();

    $docs = [];
    $docs[] = ["title" => "handbook", "url" => \config\HANDBOOKURI, "updatedepoch" => filemtime(\config\HANDBOOKDIR)];
/*    $docs[] = ["title" => "API documentation", "url" => \config\APIDOCSURI, "updatedepoch" => filemtime(\config\APIDOCSDIR)]; */
    $docs[] = ["title" => "changelog", "url" => \config\CURRENTHANDBOOKURI . "CHANGELOG.txt", "updatedepoch" => filemtime(\config\CHANGELOG)];
    $docs[] = ["title" => "readme", "url" => \config\CURRENTHANDBOOKURI . "README.md", "updatedepoch" => filemtime(\config\README)];
/*    $docs[] = ["title" => "install", "url" => \config\CURRENTHANDBOOKURI. "INSTALL.md", "updatedepoch" => filemtime(\config\INSTALL)]; */
    $docs[] = ["title" => "releasenotes", "url" => \config\CURRENTHANDBOOKURI. "/current/RELEASENOTES.md", "updatedepoch" => filemtime(\config\RELEASENOTES)];

    usort($docs, [$this, "docsort"]);

    $data = [];
    $data["latestrelease"] = null; //["files" => []]; // $latestrelease;
    $data["docs"] = $docs;
//    $data["pagetemplate"] = "index.tmpl";

    $res = \bbsengine6\displaypage($data, "index.tmpl");
    return $res;
  }
}

$i = new index();
$r = $i->main();
?>
