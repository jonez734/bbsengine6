<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("database.php");

class archive
{
  private ?\PDO $dbh = null;

  private function queryAll(string $sql, array $params = []): array
  {
    $stmt = $this->dbh->prepare($sql);
    $stmt->execute($params);
    return $stmt->fetchAll(\PDO::FETCH_ASSOC);
  }

  private function releaseFiles(int $releaseId): array
  {
    return $this->queryAll(
      "SELECT * FROM repo.file WHERE releaseid = :releaseid AND hidden = 'f' ORDER BY filepath",
      [":releaseid" => $releaseId]
    );
  }

  private function releaseProjectFilter(): string
  {
    return "p.hidden = 'f' AND r.hidden = 'f' AND p.id = r.projectid AND p.name LIKE 'bbsengine%'";
  }

  private function displayYears(): void
  {
    $years = $this->queryAll(
      "SELECT EXTRACT(YEAR FROM r.datereleased)::int AS year, COUNT(*)::int AS count " .
      "FROM repo.release AS r JOIN repo.project AS p ON p.id = r.projectid " .
      "WHERE " . $this->releaseProjectFilter() . " GROUP BY 1 ORDER BY 1"
    );
    \bbsengine6\displaypage(["years" => $years], "archive-display.tmpl");
  }

  private function displayYear(int $year): void
  {
    $start = sprintf("%04d-01-01", $year);
    $end = sprintf("%04d-01-01", $year + 1);
    $sql = "SELECT months.month, COALESCE(releases.count, 0)::int AS count, " .
      "TO_CHAR(MAKE_DATE(:year, months.month, 1), 'Month') AS monthname " .
      "FROM GENERATE_SERIES(1, 12) AS months(month) " .
      "LEFT JOIN (SELECT EXTRACT(MONTH FROM r.datereleased)::int AS month, COUNT(*) AS count " .
      "FROM repo.release AS r JOIN repo.project AS p ON p.id = r.projectid " .
      "WHERE " . $this->releaseProjectFilter() . " AND r.datereleased >= :start AND r.datereleased < :end " .
      "GROUP BY 1) AS releases ON releases.month = months.month ORDER BY months.month";
    $months = $this->queryAll($sql, [":year" => $year, ":start" => $start, ":end" => $end]);
    \bbsengine6\displaypage(["year" => $year, "months" => $months], "archive-year.tmpl");
  }

  private function displayMonth(int $year, int $month): void
  {
    $start = new \DateTimeImmutable(sprintf("%04d-%02d-01", $year, $month));
    $end = $start->modify("+1 month");
    $daysInMonth = (int)$start->format("t");
    $monthNumber = (int)$start->format("n");
    $monthYear = (int)$start->format("Y");

    $sql = "SELECT dates.day, COALESCE(releases.count, 0)::int AS count, " .
      "LPAD(dates.day::text, 2, '0') AS twodigitday " .
      "FROM GENERATE_SERIES(1, CAST(:days AS integer)) AS dates(day) " .
      "LEFT JOIN (SELECT EXTRACT(DAY FROM r.datereleased)::int AS day, COUNT(*) AS count " .
      "FROM repo.release AS r JOIN repo.project AS p ON p.id = r.projectid " .
      "WHERE " . $this->releaseProjectFilter() . " AND r.datereleased >= :start AND r.datereleased < :end " .
      "GROUP BY 1) AS releases ON releases.day = dates.day ORDER BY dates.day";
    $days = $this->queryAll($sql, [
      ":days" => $daysInMonth,
      ":start" => $start->format("Y-m-d"),
      ":end" => $end->format("Y-m-d"),
    ]);

    $data = [
      "days" => $days,
      "cal" => [
        "shortmonthname" => $start->format("M"),
        "longmonthname" => $start->format("F"),
        "twodigitmonth" => sprintf("%02d", $monthNumber),
        "year" => $monthYear,
      ],
    ];
    \bbsengine6\displaypage($data, "archive-month.tmpl");
  }

  private function displayDay(int $year, int $month, int $day): void
  {
    $start = new \DateTimeImmutable(sprintf("%04d-%02d-%02d", $year, $month, $day));
    if ($start->format("Y-m-d") !== sprintf("%04d-%02d-%02d", $year, $month, $day)) {
      http_response_code(404);
      \bbsengine6\page\error("No releases found for that date.", 404);
      return;
    }
    $end = $start->modify("+1 day");
    $sql = "SELECT r.* FROM repo.release AS r JOIN repo.project AS p ON p.id = r.projectid " .
      "WHERE " . $this->releaseProjectFilter() . " AND r.datereleased >= :start AND r.datereleased < :end " .
      "ORDER BY r.datereleased DESC";
    $rows = $this->queryAll($sql, [
      ":start" => $start->format("Y-m-d"),
      ":end" => $end->format("Y-m-d"),
    ]);

    $releases = [];
    foreach ($rows as $release) {
      $release["files"] = $this->releaseFiles((int)$release["id"]);
      $releases[] = $release;
    }
    \bbsengine6\displaypage(["day" => $start->format("Y-m-d"), "releases" => $releases], "archive-day.tmpl");
  }

  private function requestInteger(string $key): ?int
  {
    if (!array_key_exists($key, $_GET)) {
      return null;
    }
    $value = $_GET[$key];
    if (!is_string($value) || preg_match('/\A[0-9]{1,4}\z/', $value) !== 1) {
      return -1;
    }
    return (int)$value;
  }

  function main(): void
  {
    \bbsengine6\session\start();
    \bbsengine6\setcurrentpage("archive");

    $year = $this->requestInteger("year");
    $month = $this->requestInteger("month");
    $day = $this->requestInteger("day");
    if ($year === -1 || $month === -1 || $day === -1
        || ($year !== null && ($year < 1 || $year > 9998))
        || ($month !== null && ($month < 1 || $month > 12))
        || ($day !== null && ($day < 1 || $day > 31))) {
      http_response_code(400);
      \bbsengine6\page\error("Invalid archive date.", 400);
      return;
    }

    try {
      $this->dbh = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
      if ($year === null && $month === null && $day === null) {
        $this->displayYears();
        return;
      }
      if ($year !== null && $month === null && $day === null) {
        $this->displayYear($year);
        return;
      }
      if ($year !== null && $month !== null && $day === null) {
        $this->displayMonth($year, $month);
        return;
      }
      if ($year !== null && $month !== null && $day !== null) {
        $this->displayDay($year, $month, $day);
        return;
      }
      http_response_code(400);
      \bbsengine6\page\error("Invalid archive date.", 400);
    } catch (\Throwable $e) {
      \bbsengine6\util\logentry("archive: failed to render archive query");
      http_response_code(500);
      \bbsengine6\page\error("The archive is temporarily unavailable.", 500);
    }
  }
}

(new archive())->main();

?>
