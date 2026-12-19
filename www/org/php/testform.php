<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("libmember.php");

\bbsengine6\session\start();
if (\bbsengine6\member\lib\checkflag("SYSOP") !== true) {
    http_response_code(404);
    echo "Not found";
    exit;
}

function org_testform_submitted(array $values): bool
{
    $data = [
        "textinput" => is_string($values["textinput"] ?? null) ? $values["textinput"] : "",
        "textarea" => is_string($values["anothertest"] ?? null) ? $values["anothertest"] : "",
    ];
    \bbsengine6\displaypage($data, "testform-result.tmpl");
    return true;
}

$form = \bbsengine6\getquickform("org-test-form", "post", ["action" => "/php/testform.php"]);
$fieldset = $form->addElement("fieldset");
$fieldset->setLabel("Test Form");
$text = $fieldset->addElement("text", "textinput");
$text->setLabel("Text Input");
$text->setValue("https://example.com/");
$text->addRule("required", "Text input is required");
$textarea = $fieldset->addElement("textarea", "anothertest");
$textarea->setLabel("Text Area");
$actions = $form->addFieldset("actions");
$actions->addElement("submit", "submit", ["value" => "Test"]);

$result = \bbsengine6\handleform($form, "org_testform_submitted");
if ($result === true) {
    exit;
}
if ($result instanceof \PEAR) {
    http_response_code(400);
}

$renderer = \bbsengine6\getquickformrenderer();
$form->render($renderer);
\bbsengine6\displayform($renderer, "Test Form");

?>
