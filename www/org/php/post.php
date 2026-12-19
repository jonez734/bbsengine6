<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("database.php");
require_once("libmember.php");
require_once("bbsenginedotorg.php");

function org_post_id($value): ?int
{
    if (is_int($value)) {
        return $value > 0 ? $value : null;
    }
    if (!is_string($value) || preg_match('/\A[1-9][0-9]{0,9}\z/', $value) !== 1) {
        return null;
    }
    return (int)$value;
}

function org_post_slug(string $title): string
{
    $slug = strtolower(trim($title));
    $slug = preg_replace('/[^a-z0-9]+/', '-', $slug) ?? '';
    $slug = trim($slug, '-');
    return $slug !== '' ? $slug : 'post-' . substr(hash('sha256', $title), 0, 12);
}

function org_post_checkbox($value): bool
{
    if (is_bool($value)) {
        return $value;
    }
    if (is_int($value)) {
        return $value === 1;
    }
    return is_string($value) && in_array(strtolower($value), ['1', 'on', 'yes', 'true'], true);
}

class post
{
    private function pdo(): \PDO
    {
        return \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    }

    private function showForm(string $mode, ?array $postData = null): void
    {
        $form = \bbsengine6\getquickform(
            "org-post-" . $mode,
            "post",
            ["action" => "/php/post.php?mode=" . rawurlencode($mode)]
        );
        $form->getElement("mode")->setValue($mode);
        if ($postData !== null) {
            $form->getElement("id")->setValue((string)$postData["id"]);
        }

        $fieldset = $form->addElement("fieldset");
        $fieldset->setLabel($mode === "edit" ? "Edit Post" : "Add Post");

        $title = $fieldset->addElement("text", "title");
        $title->setLabel("Title");
        $title->addRule("required", "Title is required.");
        $title->addRule("maxlength", "Title must be 200 characters or fewer.", 200);

        $membersOnly = $fieldset->addElement("checkbox", "membersonly");
        $membersOnly->setLabel("Post will only be visible to members.");

        $body = $fieldset->addElement("textarea", "body", ["cols" => 45, "rows" => 15]);
        $body->setLabel("Message");
        $body->addRule("required", "Message is required.");
        $body->addRule("maxlength", "Message must be 100,000 characters or fewer.", 100000);

        $actions = $form->addFieldset("actions");
        $actions->addElement("submit", "submit", ["value" => $mode === "edit" ? "Edit Post" : "Add Post"]);

        if ($postData !== null) {
            $form->setDefaults([
                "title" => (string)($postData["title"] ?? ""),
                "body" => (string)($postData["body"] ?? ""),
                "membersonly" => \bbsengine6\util\toboolean($postData["membersonly"] ?? false),
            ]);
        }

        if ($form->isSubmitted()
            && (($_SERVER["REQUEST_METHOD"] ?? "") !== "POST"
                || !\bbsengine6\util\csrfCheckRequest())) {
            http_response_code(403);
            \bbsengine6\page\error("Request could not be verified.", 403);
            return;
        }

        $callback = $mode === "edit"
            ? function (array $values) { return $this->updatePost($values); }
            : function (array $values) { return $this->insertPost($values); };
        $result = \bbsengine6\handleform($form, $callback);
        if ($result === true) {
            return;
        }
        if ($result instanceof \PEAR) {
            http_response_code(400);
            \bbsengine6\page\error("Post could not be saved. Check the form and your account permissions.", 400);
            return;
        }

        $renderer = \bbsengine6\getquickformrenderer();
        $form->render($renderer);
        \bbsengine6\displayform($renderer, $mode === "edit" ? "Edit Post" : "Add Post");
    }

    private function insertPost(array $values)
    {
        if (!accesspost("add")) {
            return \PEAR::raiseError("Permission denied.");
        }
        $title = $values["title"] ?? null;
        $body = $values["body"] ?? null;
        if (!is_string($title) || !is_string($body)
            || trim($title) === "" || trim($body) === ""
            || strlen($title) > 200 || strlen($body) > 100000) {
            return \PEAR::raiseError("Invalid post content.");
        }

        $memberId = getcurrentorgmemberid();
        if ($memberId === null || $memberId < 1) {
            return \PEAR::raiseError("Your account is not linked to an org profile.");
        }

        $pdo = $this->pdo();
        try {
            $pdo->beginTransaction();
            $stmt = $pdo->prepare(
                "INSERT INTO __post " .
                "(title, dateposted, postedbyid, modifiedbyid, datemodified, name, body, approved, membersonly) " .
                "VALUES (:title, now(), :postedbyid, :modifiedbyid, now(), :name, :body, :approved, :membersonly) " .
                "RETURNING id"
            );
            $stmt->execute([
                ":title" => trim($title),
                ":postedbyid" => $memberId,
                ":modifiedbyid" => $memberId,
                ":name" => org_post_slug($title),
                ":body" => $body,
                ":approved" => "f",
                ":membersonly" => org_post_checkbox($values["membersonly"] ?? null),
            ]);
            $postId = (int)$stmt->fetchColumn();
            if ($postId < 1) {
                throw new \RuntimeException("post insert returned no ID");
            }
            $category = $pdo->prepare("INSERT INTO map_post_category (postid, categorypath) VALUES (:id, :path)");
            $category->execute([":id" => $postId, ":path" => "top"]);
            $pdo->commit();
        } catch (\Throwable $e) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            \bbsengine6\util\logentry("post.insert: database operation failed");
            return \PEAR::raiseError("Post could not be saved.");
        }

        \bbsengine6\page\redirect("OK. Post Added.");
        return true;
    }

    private function updatePost(array $values)
    {
        if (!accesspost("edit")) {
            return \PEAR::raiseError("Permission denied.");
        }
        $id = org_post_id($values["id"] ?? null);
        $title = $values["title"] ?? null;
        $body = $values["body"] ?? null;
        if ($id === null || !is_string($title) || !is_string($body)
            || trim($title) === "" || trim($body) === ""
            || strlen($title) > 200 || strlen($body) > 100000) {
            return \PEAR::raiseError("Invalid post content.");
        }
        $memberId = getcurrentorgmemberid();
        if ($memberId === null || $memberId < 1) {
            return \PEAR::raiseError("Your account is not linked to an org profile.");
        }

        try {
            $stmt = $this->pdo()->prepare(
                "UPDATE __post SET title = :title, body = :body, modifiedbyid = :memberid, " .
                "datemodified = now(), name = :name, membersonly = :membersonly WHERE id = :id"
            );
            $stmt->execute([
                ":title" => trim($title),
                ":body" => $body,
                ":memberid" => $memberId,
                ":name" => org_post_slug($title),
                ":membersonly" => org_post_checkbox($values["membersonly"] ?? null),
                ":id" => $id,
            ]);
            if ($stmt->rowCount() !== 1) {
                return \PEAR::raiseError("Post not found.");
            }
        } catch (\Throwable $e) {
            \bbsengine6\util\logentry("post.update: database operation failed");
            return \PEAR::raiseError("Post could not be updated.");
        }

        \bbsengine6\page\redirect("OK. Post Updated");
        return true;
    }

    private function renderDeleteConfirmation(array $postData): void
    {
        \bbsengine6\displaypage([
            "post" => $postData,
            "csrfToken" => \bbsengine6\util\csrfGetToken(),
        ], "post-delete-confirmation.tmpl");
    }

    private function deletePost(int $id): void
    {
        $postData = getpost($id);
        if (!is_array($postData)) {
            http_response_code(404);
            \bbsengine6\page\error("Post not found.", 404);
            return;
        }
        if (!accesspost("delete", $postData)) {
            http_response_code(403);
            \bbsengine6\page\error("Permission denied.", 403);
            return;
        }

        if (($_SERVER["REQUEST_METHOD"] ?? "GET") === "GET") {
            $this->renderDeleteConfirmation($postData);
            return;
        }
        if (($_SERVER["REQUEST_METHOD"] ?? "") !== "POST"
            || !\bbsengine6\util\csrfCheckRequest()
            || ($_POST["confirm"] ?? null) !== "1") {
            http_response_code(403);
            \bbsengine6\page\error("Request could not be verified.", 403);
            return;
        }

        try {
            $stmt = $this->pdo()->prepare("DELETE FROM __post WHERE id = :id");
            $stmt->execute([":id" => $id]);
            if ($stmt->rowCount() !== 1) {
                http_response_code(404);
                \bbsengine6\page\error("Post not found.", 404);
                return;
            }
        } catch (\Throwable $e) {
            \bbsengine6\util\logentry("post.delete: database operation failed");
            http_response_code(500);
            \bbsengine6\page\error("Post could not be deleted.", 500);
            return;
        }
        \bbsengine6\page\redirect("Post Deleted");
    }

    private function viewPost(int $id): void
    {
        $postData = getpost($id);
        if (!is_array($postData)) {
            http_response_code(404);
            \bbsengine6\page\error("Post not found.", 404);
            return;
        }
        if (!accesspost("view", $postData)) {
            http_response_code(403);
            \bbsengine6\page\error("Permission denied.", 403);
            return;
        }
        \bbsengine6\setcurrentpage("post");
        \bbsengine6\setcurrentaction("view");
        \bbsengine6\displaypage(["post" => $postData], "post.tmpl");
    }

    function main(): void
    {
        \bbsengine6\session\start();
        $method = $_SERVER["REQUEST_METHOD"] ?? "GET";
        $mode = $method === "POST" ? ($_POST["mode"] ?? null) : ($_GET["mode"] ?? null);
        if (!is_string($mode)) {
            http_response_code(400);
            \bbsengine6\page\error("Invalid post request.", 400);
            return;
        }

        if ($mode === "add") {
            if (!accesspost("add")) {
                http_response_code(403);
                \bbsengine6\page\error("Permission denied.", 403);
                return;
            }
            \bbsengine6\setcurrentpage("post");
            \bbsengine6\setcurrentaction("add");
            $this->showForm("add");
            return;
        }

        $id = org_post_id($method === "POST" ? ($_POST["id"] ?? null) : ($_GET["id"] ?? null));
        if ($id === null) {
            http_response_code(400);
            \bbsengine6\page\error("Invalid post ID.", 400);
            return;
        }

        if ($mode === "view") {
            $this->viewPost($id);
        } elseif ($mode === "edit") {
            $postData = getpost($id);
            if (!is_array($postData) || !accesspost("edit", $postData)) {
                http_response_code(is_array($postData) ? 403 : 404);
                \bbsengine6\page\error(is_array($postData) ? "Permission denied." : "Post not found.", http_response_code());
                return;
            }
            \bbsengine6\setcurrentpage("post");
            \bbsengine6\setcurrentaction("edit");
            $this->showForm("edit", $postData);
        } elseif ($mode === "delete") {
            $this->deletePost($id);
        } else {
            http_response_code(400);
            \bbsengine6\page\error("Invalid post request.", 400);
        }
    }
}

(new post())->main();

?>
