<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");

require_once("config.php");
require_once("engine.php");

function smarty_function_apidocs($options, Smarty_Internal_Template $template)
{
//    logentry("function.apidocs.100: options=".var_export($options, True));
    $type = isset($options["type"]) ? $options["type"] : "function";
    $project = isset($options["project"]) ? $options["project"] : "bbsengine6";
    $name = isset($options["name"]) ? $options["name"] : "NEEDINFO";
    $title = isset($options["title"]) ? $options["title"] : $name;
    $title = is_scalar($title) ? (string)$title : "";
    $file = isset($options["file"]) ? $options["file"] : "bbsengine6";
    $version = isset($options["version"]) ? $options["version"] : "current";

    foreach (["project" => $project, "file" => $file, "type" => $type, "name" => $name, "version" => $version] as $value) {
        if (!is_string($value) || preg_match('/\A[A-Za-z0-9._-]{1,80}\z/', $value) !== 1) {
            return htmlspecialchars($title, ENT_QUOTES | ENT_SUBSTITUTE, "UTF-8");
        }
    }
    $href = "/" . rawurlencode($version) . "/apidocs/packages/" . rawurlencode($file) . ".html#" . rawurlencode($type . "_" . $name);
    $link = "<a class=\"apidocs\" href=\"" . htmlspecialchars($href, ENT_QUOTES | ENT_SUBSTITUTE, "UTF-8") . "\">" . htmlspecialchars($title, ENT_QUOTES | ENT_SUBSTITUTE, "UTF-8") . "</a>";
    return $link;
}

?>
