"""This file contains the attribute container store serializers."""

from acstore import interface as acstore_interface

from dfdatetime import serializer as dfdatetime_serializer

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as dfvfs_path_spec_factory


class JSONDateTimeAttributeSerializer(acstore_interface.AttributeSerializer):
    """JSON date time values attribute serializer."""

    def DeserializeValue(self, value):
        """Deserializes a value.

        Args:
          value (dict[str, object]): serialized value.

        Returns:
          dfdatetime.DateTimeValues: runtime value.
        """
        return dfdatetime_serializer.Serializer.ConvertJSONToDateTimeValues(value)

    def SerializeValue(self, value):
        """Serializes a value.

        Args:
          value (dfdatetime.DateTimeValues): runtime value.

        Returns:
          dict[str, object]: serialized value.
        """
        return dfdatetime_serializer.Serializer.ConvertDateTimeValuesToJSON(value)


class JSONPathSpecAttributeSerializer(acstore_interface.AttributeSerializer):
    """JSON path specification attribute serializer."""

    def DeserializeValue(self, value):
        """Deserializes a value.

        Args:
          value (dict[str, object]): serialized value.

        Returns:
          dfvfs.PathSpec: runtime value.
        """
        json_dict = dict(value)
        type_indicator = json_dict.pop("type_indicator", None)

        if "parent" in json_dict:
            json_dict["parent"] = self.DeserializeValue(json_dict["parent"])

        # Remove the class type from the JSON dictionary since we cannot pass it.
        json_dict.pop("__type__", None)

        path_spec = dfvfs_path_spec_factory.Factory.NewPathSpec(
            type_indicator, **json_dict
        )

        if type_indicator == dfvfs_definitions.TYPE_INDICATOR_OS:
            # dfvfs.OSPathSpec() will change the location to an absolute path
            # here we want to preserve the original location.
            path_spec.location = json_dict.get("location")

        return path_spec

    def SerializeValue(self, value):
        """Serializes a value.

        Args:
          value (dfvfs.PathSpec): runtime value.

        Returns:
          str: serialized value.
        """
        json_dict = {"__type__": "PathSpec"}
        for property_name in dfvfs_path_spec_factory.Factory.PROPERTY_NAMES:
            property_value = getattr(value, property_name, None)
            if property_value is not None:
                json_dict[property_name] = property_value

        if value.HasParent():
            json_dict["parent"] = self.SerializeValue(value.parent)

        json_dict["type_indicator"] = value.type_indicator
        location = getattr(value, "location", None)
        if location:
            json_dict["location"] = location

        return json_dict


class JSONPathSpecListAttributeSerializer(acstore_interface.AttributeSerializer):
    """JSON path specification list attribute serializer."""

    def __init__(self):
        """Initializes a JSON path specification list attribute serializer."""
        super().__init__()
        self._path_spec_serializer = JSONPathSpecAttributeSerializer()

    def DeserializeValue(self, value):
        """Deserializes a value.

        Args:
          value (list[dict[str, object]]): serialized value.

        Returns:
          list[dfvfs.PathSpec]: runtime value.
        """
        return [
            self._path_spec_serializer.DeserializeValue(path_spec_dict)
            for path_spec_dict in value
        ]

    def SerializeValue(self, value):
        """Serializes a value.

        Args:
          value (list[dfvfs.PathSpec]): runtime value.

        Returns:
          list[dict[str, object]]: serialized value.
        """
        return [
            self._path_spec_serializer.SerializeValue(path_spec) for path_spec in value
        ]


class JSONValueListAttributeSerializer(acstore_interface.AttributeSerializer):
    """JSON value list attribute serializer."""

    def DeserializeValue(self, value):
        """Deserializes a value.

        Args:
          value (list[int|str]): serialized value.

        Returns:
          list[int|str]: runtime value.
        """
        return value

    def SerializeValue(self, value):
        """Serializes a value.

        Args:
          value (list[int|str]): runtime value.

        Returns:
          list[int|str]: serialized value.
        """
        return value
