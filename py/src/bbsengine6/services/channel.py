# bbsengine6/services/channel.py
# ChannelService - channel configuration and access control.
#
# Phase: Channel Access Control
#
# Channels are named pub/sub topics backed by an in-memory subscription
# state (bbsengine6.net.ChannelState) and a persistent configuration row
# in engine.__channel. The persistent row holds the announce_only flag and
# the list of explicit announcer monikers.
#
# Anyone may subscribe and read from a channel. The announce_only flag
# restricts publishing to:
#   - the configured list of announcers
#   - sysops (always allowed by default)

from typing import Any, Dict, List, Optional

from bbsengine6 import database, member as member_module

# Subscribe authorities. A callable ``(channel_name, moniker) -> Optional[bool]`` registered by an
# application. The first authority that returns a boolean decides; ``None`` means "no opinion".
# bbsengine6 knows nothing about the application's objects (tables, rooms); it only asks.
_subscribe_authorities: List[Any] = []


def register_subscribe_authority(authority: Any) -> None:
    """Register a subscribe authority. Idempotent for the same callable."""
    if authority not in _subscribe_authorities:
        _subscribe_authorities.append(authority)


def unregister_subscribe_authority(authority: Any) -> None:
    """Remove a previously registered subscribe authority, if present."""
    if authority in _subscribe_authorities:
        _subscribe_authorities.remove(authority)


class ChannelService:
    """Service for channel configuration and publish-permission checks."""

    def __init__(self, args: Any):
        self.args = args

    def create_channel(
        self,
        name: str,
        createdby: str,
        description: Optional[str] = None,
        announce_only: bool = False,
        announcers: Optional[List[str]] = None,
        subscribe_restricted: bool = False,
        publish_requires_subscription: bool = False,
    ) -> Dict[str, Any]:
        """Create a new channel.

        Args:
            name: Unique channel name (used as the pub/sub topic).
            createdby: Moniker of the creating member.
            description: Optional human description.
            announce_only: If True, only announcers (and sysops) may publish.
            announcers: Optional list of initial announcer monikers.
            subscribe_restricted: If True, a session may subscribe only when a registered
                subscribe authority allows it (sysop is always allowed).
            publish_requires_subscription: If True, publishing requires the publisher to be
                subscribed (sysop is always allowed).

        Returns:
            Dict with success status and the new channel record.
        """
        if not name:
            return {"success": False, "message": "Channel name required"}

        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    "SELECT id FROM $engine.__channel WHERE name = :name",
                    name=name,
                )
            )
            if cur.fetchone():
                return {"success": False, "message": "Channel already exists"}

            cur.execute(
                database.query(
                    """INSERT INTO $engine.__channel
                               (name, description, announce_only, createdby,
                                subscribe_restricted, publish_requires_subscription)
                           VALUES (:name, :description, :announce_only, :createdby,
                                   :subscribe_restricted, :publish_requires_subscription)
                           RETURNING id, name, description, announce_only,
                                     createdby, datecreated,
                                     subscribe_restricted, publish_requires_subscription""",
                    name=name,
                    description=description,
                    announce_only=announce_only,
                    createdby=createdby,
                    subscribe_restricted=subscribe_restricted,
                    publish_requires_subscription=publish_requires_subscription,
                )
            )
            row = cur.fetchone()
            if not row:
                return {"success": False, "message": "Failed to create channel"}
            channel_id = row["id"]

            if announce_only and announcers:
                for moniker in announcers:
                    cur.execute(
                        database.query(
                            """INSERT INTO $engine.__channel_announcer
                                       (channel_id, moniker, addedby)
                                   VALUES (:channel_id, :moniker, :addedby)
                                   ON CONFLICT DO NOTHING""",
                            channel_id=channel_id,
                            moniker=moniker,
                            addedby=createdby,
                        )
                    )

            return {
                "success": True,
                "channel": {
                    "id": channel_id,
                    "name": row["name"],
                    "description": row["description"],
                    "announce_only": row["announce_only"],
                    "createdby": row["createdby"],
                    "datecreated": row["datecreated"],
                    "subscribe_restricted": row["subscribe_restricted"],
                    "publish_requires_subscription": row["publish_requires_subscription"],
                },
            }

    def get_channel(self, name: str) -> Optional[Dict[str, Any]]:
        """Get a channel by name from the engine.channel view.

        Returns:
            Dict with channel fields (including the announcers list) or None.
        """
        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    """SELECT id, name, description, announce_only,
                                  createdby, datecreated, datemodified, announcers,
                                  subscribe_restricted, publish_requires_subscription
                           FROM $engine.channel
                           WHERE name = :name""",
                    name=name,
                )
            )
            row = cur.fetchone()
            if not row:
                return None
            return dict(row)

    def list_channels(
        self,
        limit: int = 100,
        offset: int = 0,
        announce_only: Optional[bool] = None,
    ) -> List[Dict[str, Any]]:
        """List configured channels with pagination and optional filtering.

        Args:
            limit: Maximum number of channels to return (default 100).
            offset: Number of channels to skip (default 0).
            announce_only: When True, only return announce-only channels;
                when False, only return open channels; when None, return
                all.

        Returns:
            List of channel dicts ordered by name.
        """
        clauses = []
        params: Dict[str, Any] = {"limit": limit, "offset": offset}
        if announce_only is not None:
            clauses.append("announce_only = :announce_only")
            params["announce_only"] = announce_only

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    f"""SELECT id, name, description, announce_only,
                                   createdby, datecreated, datemodified, announcers
                            FROM $engine.channel
                            {where_sql}
                            ORDER BY name
                            LIMIT :limit OFFSET :offset""",
                    **params,
                )
            )
            return [dict(row) for row in cur.fetchall()]

    def set_announce_only(
        self, name: str, announce_only: bool, by_moniker: str
    ) -> Dict[str, Any]:
        """Toggle the announce_only flag on a channel.

        Authorization: sysop OR the channel's creator (``createdby``).

        Args:
            name: Channel name.
            announce_only: New value for the flag.
            by_moniker: Moniker performing the change (for auth check).

        Returns:
            Dict with success status.
        """
        verdict = self._require_authority(name, by_moniker)
        if verdict is not None:
            return verdict

        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    """UPDATE $engine.__channel
                           SET announce_only = :announce_only,
                               datemodified = NOW()
                           WHERE name = :name""",
                    announce_only=announce_only,
                    name=name,
                )
            )
            if cur.rowcount == 0:
                return {"success": False, "message": "Channel not found"}
            return {"success": True, "message": "Updated"}

    def add_announcer(
        self, channel_name: str, moniker: str, addedby: str
    ) -> Dict[str, Any]:
        """Add a moniker to a channel's announcer list.

        Authorization: sysop OR the channel's creator (``createdby``).

        Returns:
            Dict with success status.
        """
        verdict = self._require_authority(channel_name, addedby)
        if verdict is not None:
            return verdict

        # Member existence check shares the connection with the INSERT below.
        # ``verifyMemberFound`` requires a pool kwarg that ``add_announcer``
        # doesn't carry; doing the check inline avoids an extra connection
        # round-trip and works for callers that don't manage a pool.
        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    "SELECT 1 FROM $engine.member WHERE moniker = :moniker",
                    moniker=moniker,
                )
            )
            if cur.fetchone() is None:
                return {"success": False, "message": "Member not found"}
            cur.execute(
                database.query(
                    "SELECT id FROM $engine.__channel WHERE name = :name",
                    name=channel_name,
                )
            )
            row = cur.fetchone()
            if not row:
                return {"success": False, "message": "Channel not found"}
            channel_id = row["id"]

            cur.execute(
                database.query(
                    """INSERT INTO $engine.__channel_announcer
                               (channel_id, moniker, addedby)
                           VALUES (:channel_id, :moniker, :addedby)
                           ON CONFLICT DO NOTHING""",
                    channel_id=channel_id,
                    moniker=moniker,
                    addedby=addedby,
                )
            )
            return {"success": True, "message": "Announcer added"}

    def remove_announcer(
        self, channel_name: str, moniker: str, actor_moniker: str
    ) -> Dict[str, Any]:
        """Remove a moniker from a channel's announcer list.

        Authorization: sysop OR the channel's creator (``createdby``).

        Args:
            channel_name: Channel name.
            moniker: Member being removed from the announcer list.
            actor_moniker: Member performing the removal (auth check).

        Returns:
            Dict with success status.
        """
        verdict = self._require_authority(channel_name, actor_moniker)
        if verdict is not None:
            return verdict

        with database.connect(self.args, set_role=False) as conn, database.cursor(conn) as cur:
            cur.execute(
                database.query(
                    """DELETE FROM $engine.__channel_announcer
                           WHERE moniker = :moniker
                             AND channel_id = (
                                 SELECT id FROM $engine.__channel
                                 WHERE name = :name
                             )""",
                    moniker=moniker,
                    name=channel_name,
                )
            )
            if cur.rowcount == 0:
                return {"success": False, "message": "Announcer not found"}
            return {"success": True, "message": "Announcer removed"}

    def _require_authority(
        self, channel_name: str, by_moniker: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Authorize a mutating channel operation.

        Returns ``None`` if ``by_moniker`` is a sysop or the channel's
        creator. Returns an error dict otherwise. ``None`` on success is
        the conventional sentinel for "no error" — callers do
        ``if verdict is not None: return verdict``.

        Args:
            channel_name: Channel name (used to look up the creator).
            by_moniker: Actor performing the operation.

        Returns:
            ``None`` on success; ``{"success": False, ...}`` on denial.
        """
        if not by_moniker:
            return {"success": False, "message": "Actor moniker required"}
        if member_module.issysop(self.args, moniker=by_moniker) is True:
            return None
        channel = self.get_channel(channel_name)
        if not channel:
            return {"success": False, "message": "Channel not found"}
        if channel.get("createdby") == by_moniker:
            return None
        return {
            "success": False,
            "message": (
                "Permission denied: sysop or channel creator required"
            ),
        }

    def can_subscribe(
        self, channel_name: str, moniker: str, is_sysop: Optional[bool] = None
    ) -> Dict[str, Any]:
        """Check whether a moniker may subscribe to a channel.

        Open channels (``subscribe_restricted`` false) allow any authenticated member. A restricted
        channel allows a sysop always, and otherwise asks each registered subscribe authority; the
        first authority that returns a boolean decides. With no authority to answer, a restricted
        channel denies. Member DM channels (``member:<moniker>``) are owner-only.

        Returns:
            Dict with ``allowed`` (bool) and ``reason`` (str).
        """
        if channel_name.startswith("member:"):
            owner = channel_name[len("member:"):]
            if owner and moniker == owner:
                return {"allowed": True, "reason": "Member channel owner"}
            return {"allowed": False, "reason": "Member channel: only its owner may subscribe"}

        if is_sysop is None:
            is_sysop = member_module.issysop(self.args, moniker=moniker) is True

        channel = self.get_channel(channel_name)
        if not channel:
            return {"allowed": False, "reason": "Channel not found"}

        if not channel.get("subscribe_restricted"):
            return {"allowed": True, "reason": "Channel is open"}

        if is_sysop:
            return {"allowed": True, "reason": "Sysop"}

        for authority in list(_subscribe_authorities):
            try:
                verdict = authority(channel_name, moniker)
            except Exception as e:  # an authority must not crash the subscribe path
                return {"allowed": False, "reason": f"Subscribe authority failed: {e}"}
            if verdict is True:
                return {"allowed": True, "reason": "Subscribe authority allowed"}
            if verdict is False:
                return {"allowed": False, "reason": "Subscribe authority denied"}

        return {"allowed": False, "reason": "Channel is restricted and no authority allowed it"}

    def can_publish(
        self,
        channel_name: str,
        moniker: str,
        is_sysop: Optional[bool] = None,
        subscribed: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Check whether a moniker may publish to a channel.

        Non-announce-only channels allow any authenticated member to publish.

        Announce-only channels allow publishing if the moniker is:
          - a sysop (always), or
          - listed in the channel's announcers.

        Args:
            channel_name: Channel name.
            moniker: Member attempting to publish.
            is_sysop: Optional cached sysop flag. If None, looks it up.
            subscribed: Whether the publisher is subscribed. Only consulted for channels with
                ``publish_requires_subscription``; the caller (transport) knows the answer.

        Returns:
            Dict with ``allowed`` (bool) and ``reason`` (str).
        """
        # Per-member DM channels (``member:<moniker>``) are not rows in the
        # channel table. They exist by name. Only the member the channel is
        # named for may publish to it, including sysops: a sysop must not be
        # able to write a DM channel as someone else.
        if channel_name.startswith("member:"):
            owner = channel_name[len("member:"):]
            if owner and moniker == owner:
                return {"allowed": True, "reason": "Member channel owner"}
            return {
                "allowed": False,
                "reason": "Member channel: only its owner may publish",
            }

        if is_sysop is None:
            is_sysop = member_module.issysop(self.args, moniker=moniker) is True

        channel = self.get_channel(channel_name)
        if not channel:
            return {"allowed": False, "reason": "Channel not found"}

        if is_sysop:
            return {"allowed": True, "reason": "Sysop"}

        if channel.get("publish_requires_subscription") and subscribed is not True:
            return {
                "allowed": False,
                "reason": "Channel requires a subscription to publish",
            }

        if not channel["announce_only"]:
            return {"allowed": True, "reason": "Channel is open"}

        if is_sysop:
            return {"allowed": True, "reason": "Sysop"}

        announcers = channel.get("announcers") or []
        if moniker in announcers:
            return {"allowed": True, "reason": "Announcer"}

        return {
            "allowed": False,
            "reason": "Channel is announce-only; sender is not an announcer",
        }


def can_list_members(channel: Dict[str, Any], moniker: str, is_sysop: bool, is_member: bool) -> bool:
    """Whether ``moniker`` may see ``channel``'s member list.

    A public channel lists its members for anyone. A private channel (the default) lists them for its members and for
    sysops. A channel with no ``private`` value is treated as private, so the safe default holds.
    """
    if is_sysop:
        return True
    if channel.get("private", True) is False:
        return True
    return bool(is_member)


class _Subscriptions:
    """Stored, opt-in channel subscriptions (engine.__channel_subscriber).

    A member changes only their own subscription: ``acting`` must be the member named by ``moniker``. Subscribing
    twice and unsubscribing when not subscribed are no-ops reported as ``changed: False``. The storage helpers are
    methods so tests can replace them without a database.
    """

    def subscribe(self, moniker: str, channel_name: str, acting: str, **kwargs) -> Dict[str, Any]:
        if not acting or acting != moniker:
            return {"ok": False, "code": "forbidden", "message": "you may only change your own subscriptions"}
        if self._exists(channel_name, moniker, **kwargs):
            return {"ok": True, "changed": False}
        self._add(channel_name, moniker, **kwargs)
        return {"ok": True, "changed": True}

    def unsubscribe(self, moniker: str, channel_name: str, acting: str, **kwargs) -> Dict[str, Any]:
        if not acting or acting != moniker:
            return {"ok": False, "code": "forbidden", "message": "you may only change your own subscriptions"}
        if not self._exists(channel_name, moniker, **kwargs):
            return {"ok": True, "changed": False}
        self._remove(channel_name, moniker, **kwargs)
        return {"ok": True, "changed": True}

    def subscribers(self, channel_name: str, viewer: Optional[str] = None, **kwargs) -> List[str]:
        """Monikers subscribed to a channel, oldest first.

        With ``viewer`` set (a caller asking on a member's behalf), the list is refused for a viewer who may not see it:
        a non-member of a private channel gets an empty list. Without ``viewer`` the server's own reads (such as news
        fan-out) get the full list.
        """
        if viewer is not None:
            channel = self._channel_row(channel_name, **kwargs) or {}
            is_member = viewer in set(self._list(channel_name, **kwargs))
            is_sysop = member_module.issysop(self.args, moniker=viewer) is True
            if not can_list_members(channel, viewer, is_sysop=is_sysop, is_member=is_member):
                return []
        return self._list(channel_name, **kwargs)

    def _channel_row(self, channel_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """The channel's row (for its privacy flag), or None when there is no such channel."""
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute("select name, private from engine.__channel where name = %s", (channel_name,))
            row = cur.fetchone()
            return {"name": row[0], "private": row[1]} if row else None

    # --- storage (database) ---

    def _exists(self, channel_name: str, moniker: str, **kwargs) -> bool:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "select 1 from engine.__channel_subscriber s join engine.__channel c on c.id = s.channel_id "
                "where c.name = %s and s.moniker = %s",
                (channel_name, moniker),
            )
            return cur.fetchone() is not None

    def _add(self, channel_name: str, moniker: str, **kwargs) -> None:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "insert into engine.__channel_subscriber (channel_id, moniker) "
                "select id, %s from engine.__channel where name = %s on conflict do nothing",
                (moniker, channel_name),
            )

    def _remove(self, channel_name: str, moniker: str, **kwargs) -> None:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "delete from engine.__channel_subscriber s using engine.__channel c "
                "where c.id = s.channel_id and c.name = %s and s.moniker = %s",
                (channel_name, moniker),
            )

    def _list(self, channel_name: str, **kwargs) -> List[str]:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "select s.moniker from engine.__channel_subscriber s join engine.__channel c on c.id = s.channel_id "
                "where c.name = %s order by s.datesubscribed, s.id",
                (channel_name,),
            )
            return [r[0] for r in cur.fetchall()]


subscriptions = _Subscriptions()


class _Mutes:
    """Push-only mute per member and channel (engine.channel_mute). A member changes only their own mute."""

    def mute(self, moniker: str, channel_name: str, acting: str, **kwargs) -> Dict[str, Any]:
        if not acting or acting != moniker:
            return {"ok": False, "code": "forbidden", "message": "you may only change your own mutes"}
        if self._exists(channel_name, moniker, **kwargs):
            return {"ok": True, "changed": False}
        self._add(channel_name, moniker, **kwargs)
        return {"ok": True, "changed": True}

    def unmute(self, moniker: str, channel_name: str, acting: str, **kwargs) -> Dict[str, Any]:
        if not acting or acting != moniker:
            return {"ok": False, "code": "forbidden", "message": "you may only change your own mutes"}
        if not self._exists(channel_name, moniker, **kwargs):
            return {"ok": True, "changed": False}
        self._remove(channel_name, moniker, **kwargs)
        return {"ok": True, "changed": True}

    def is_muted(self, channel_name: str, moniker: str, **kwargs) -> bool:
        """Used only by the live push (bed). Pending lists and history do not call this."""
        return self._exists(channel_name, moniker, **kwargs)

    def _exists(self, channel_name: str, moniker: str, **kwargs) -> bool:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "select 1 from engine.channel_mute m join engine.__channel c on c.id = m.channel_id "
                "where c.name = %s and m.moniker = %s",
                (channel_name, moniker),
            )
            return cur.fetchone() is not None

    def _add(self, channel_name: str, moniker: str, **kwargs) -> None:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "insert into engine.channel_mute (channel_id, moniker) "
                "select id, %s from engine.__channel where name = %s on conflict do nothing",
                (moniker, channel_name),
            )

    def _remove(self, channel_name: str, moniker: str, **kwargs) -> None:
        with database.connect(kwargs["args"], pool=kwargs.get("pool"), set_role=False) as c, c.cursor() as cur:
            cur.execute(
                "delete from engine.channel_mute m using engine.__channel c "
                "where c.id = m.channel_id and c.name = %s and m.moniker = %s",
                (channel_name, moniker),
            )


mutes = _Mutes()

