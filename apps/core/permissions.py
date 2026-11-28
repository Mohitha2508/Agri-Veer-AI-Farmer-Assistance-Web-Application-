from rest_framework.permissions import BasePermission


class IsOwner(BasePermission):
    """Object-level check: the record must belong to the requesting farmer."""

    message = "You do not have access to this record."

    def has_object_permission(self, request, view, obj):
        return getattr(obj, "user_id", None) == request.user.id
