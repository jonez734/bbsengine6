<?php

// Keep the old direct URL as a compatibility alias for the supported join flow.
$method = $_SERVER["REQUEST_METHOD"] ?? "GET";
header("Cache-Control: no-store");
header("Location: /join", true, $method === "POST" ? 303 : 302);
exit;

?>
