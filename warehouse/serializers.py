from rest_framework import serializers

from warehouse.models import Location, Pallet, Shuttle, StockEvent


class PalletSerializer(serializers.ModelSerializer):
    """Full pallet shape for the pallets list and nested inside a location."""

    location_code = serializers.CharField(source="location.code", read_only=True)
    loaded_by = serializers.SerializerMethodField()
    unloaded_by = serializers.SerializerMethodField()

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "status",
            "location_code",
            "loaded_at",
            "unloaded_at",
            "loaded_by",
            "unloaded_by",
        ]

    def get_loaded_by(self, obj):
        return obj.loaded_by.username if obj.loaded_by_id else None

    def get_unloaded_by(self, obj):
        return obj.unloaded_by.username if obj.unloaded_by_id else None


class LocationSerializer(serializers.ModelSerializer):
    """A cell plus its current in-stock pallet (or null). Expects the view to
    attach the in-stock pallet list via prefetch `to_attr='instock_pallets'`."""

    is_occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["id", "code", "column", "row", "is_transfer_point", "is_occupied", "pallet"]

    def _instock(self, obj):
        pallets = getattr(obj, "instock_pallets", None)
        if pallets is None:  # fallback if not prefetched
            pallets = list(obj.pallets.filter(status=Pallet.Status.IN_STOCK))
        return pallets[0] if pallets else None

    def get_is_occupied(self, obj):
        return self._instock(obj) is not None

    def get_pallet(self, obj):
        pallet = self._instock(obj)
        return PalletSerializer(pallet).data if pallet else None


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["id", "identifier", "status", "battery_percent", "updated_at"]


class StockEventSerializer(serializers.ModelSerializer):
    """A row in the recent-movements / events feed."""

    location_code = serializers.CharField(source="location.code", read_only=True)
    pallet_number = serializers.CharField(source="pallet.pallet_number", read_only=True)
    item_name = serializers.CharField(source="pallet.item_name", read_only=True)
    quantity = serializers.IntegerField(source="pallet.quantity", read_only=True)
    user = serializers.SerializerMethodField()

    class Meta:
        model = StockEvent
        fields = [
            "id",
            "event_type",
            "pallet_number",
            "item_name",
            "quantity",
            "location_code",
            "user",
            "created_at",
        ]

    def get_user(self, obj):
        return obj.user.username if obj.user_id else None


# --- operation input serializers -----------------------------------------

_PALLET_NUMBER = r"^[A-Za-z0-9-]{1,32}$"
_BARCODE = r"^[A-Za-z0-9-]{4,64}$"


class LoadSerializer(serializers.Serializer):
    pallet_number = serializers.RegexField(_PALLET_NUMBER, trim_whitespace=True)
    barcode = serializers.RegexField(_BARCODE, trim_whitespace=True)
    item_name = serializers.CharField(min_length=1, max_length=120, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    location_code = serializers.CharField(trim_whitespace=True)


class UnloadSerializer(serializers.Serializer):
    location_code = serializers.CharField(trim_whitespace=True)
