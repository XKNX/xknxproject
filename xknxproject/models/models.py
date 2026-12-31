"""Define internally used data structures."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
import logging
import re

from xknxproject import util
from xknxproject.exceptions import UnexpectedDataError
from xknxproject.models.knxproject import DPTType, IPConfig, ModuleInstanceInfos
from xknxproject.models.static import GroupAddressStyle, SpaceType
from xknxproject.zip import KNXProjContents

_LOGGER = logging.getLogger("xknxproject.log")

TranslationsType = dict[str, dict[str, str]]


class XMLGroupAddress:
    """Class that represents a group address."""

    def __init__(
        self,
        name: str,
        identifier: str,
        address: str,
        project_uid: int | None,
        description: str,
        dpt: DPTType | None,
        data_secure_key: str | None,
        comment: str,
        style: GroupAddressStyle,
        is_central: bool = False,
        is_global: bool = False,
        security: str = "Auto",
    ) -> None:
        """Initialize a group address."""
        self.name = name
        self.identifier = identifier.split("_", 1)[1]
        self.raw_address = int(address)
        self.project_uid = project_uid
        self.description = description
        self.dpt = dpt
        self.data_secure_key = data_secure_key  # Key as base64 encoded string or None
        self.comment = comment
        self.style = style
        self.is_central = is_central  # "Central"
        self.is_global = is_global  # "Global"
        self.security = security  # "Security" - Auto, On or Off
        self.address = XMLGroupAddress.str_address(self.raw_address, self.style)

    @staticmethod
    def str_address(raw_address: int, group_address_style: GroupAddressStyle) -> str:
        """Parse a given address and returns a string representation of it."""
        if group_address_style == GroupAddressStyle.FREE:
            return str(raw_address)
        main = (raw_address & 0b1111100000000000) >> 11
        if group_address_style == GroupAddressStyle.THREELEVEL:
            middle = (raw_address & 0b11100000000) >> 8
            sub = raw_address & 0b11111111
            return f"{main}/{middle}/{sub}"
        if group_address_style == GroupAddressStyle.TWOLEVEL:
            sub = raw_address & 0b11111111111
            return f"{main}/{sub}"
        raise ValueError(f"GroupAddressSyste '{group_address_style}' not supported!")

    def __repr__(self) -> str:
        """Return string representation."""
        return (
            f"{self.address} ({self.name}) - [DPT: {self.dpt}, ID: {self.identifier}]"
        )


@dataclass
class XMLGroupRange:
    """Class that represents a group range."""

    name: str
    range_start: int
    range_end: int
    group_addresses: list[int]
    group_ranges: list[XMLGroupRange]
    comment: str
    style: GroupAddressStyle
    description: str = ""

    def str_address(self) -> str:
        """Generate a string representation for the range."""
        if self.style == GroupAddressStyle.FREE:
            return f"{self.range_start}...{self.range_end}"
        if self.style == GroupAddressStyle.TWOLEVEL:
            return XMLGroupAddress.str_address(self.range_start, self.style).split(
                "/", maxsplit=1
            )[0]
        if self.style == GroupAddressStyle.THREELEVEL:
            start_address_token = XMLGroupAddress.str_address(
                self.range_start, self.style
            ).split("/")
            if (self.range_end - self.range_start) >= 2046:
                return start_address_token[0]
            return "/".join(start_address_token[0:2])
        raise ValueError(f"GroupAddressSyste '{self.style}' not supported!")


@dataclass
class XMLArea:
    """Class that represents a area."""

    address: int
    name: str
    description: str | None
    lines: list[XMLLine]
    comment: str = ""


@dataclass
class XMLLine:
    """Class that represents a Line."""

    address: int
    description: str | None
    name: str
    medium_type: str
    devices: list[DeviceInstance]
    area: XMLArea
    comment: str = ""


class DeviceInstance:
    """Class that represents a device instance."""

    def __init__(
        self,
        *,
        identifier: str,
        address: int,
        project_uid: int | None,
        name: str,
        description: str,
        last_modified: str | None,
        product_ref: str,
        hardware_program_ref: str,
        line: XMLLine,
        manufacturer: str,
        additional_addresses: list[str],
        channels: list[ChannelNode],
        com_object_instance_refs: list[ComObjectInstanceRef],
        module_instances: list[ModuleInstance],
        parameter_instance_refs: dict[str, ParameterInstanceRef],
        com_objects: list[ComObject] | None = None,
        group_object_tree: list[ChannelNode | FolderNode] | None = None,
        serial_number: str = "",
        last_download: str | None = None,
        individual_address_loaded: bool = False,
        application_program_loaded: bool = False,
        communication_part_loaded: bool = False,
        medium_config_loaded: bool = False,
        parameters_loaded: bool = False,
        comment: str = "",
        ip_config: IPConfig | None = None,
    ) -> None:
        """Initialize a Device Instance."""
        self.identifier = identifier
        self.address = address
        self.name = name  # empty string if not customized in project
        self.description = description
        self.comment = comment
        self.ip_config = ip_config  # "IPConfig" element, only for IP devices
        self.project_uid = project_uid
        self.last_modified = last_modified
        self.product_ref = product_ref
        self.hardware_program_ref = hardware_program_ref
        # Commissioning state, as ETS records it per device: the "loaded" ticks, serial number and
        # last download time. Taken verbatim from the device's project attributes - last_download
        # is the raw LastDownload string (or None when the attribute is absent), serial_number
        # defaults to "" and the loaded flags to False when their attributes are absent.
        self.serial_number = serial_number
        self.last_download = last_download
        self.individual_address_loaded = individual_address_loaded
        self.application_program_loaded = application_program_loaded
        self.communication_part_loaded = communication_part_loaded
        self.medium_config_loaded = medium_config_loaded
        self.parameters_loaded = parameters_loaded
        self.line = line
        self.area_address = line.area.address  # used for sorting
        self.line_address = line.address  # used for sorting
        self.manufacturer = manufacturer
        self.additional_addresses = additional_addresses
        # all used channels of the device, regardless of their depth in the tree
        self.channels: list[ChannelNode] = channels
        # top level nodes of the GroupObjectTree - channels and folders, nested
        self.group_object_tree: list[ChannelNode | FolderNode] = group_object_tree or []
        self.com_object_instance_refs = com_object_instance_refs
        self.module_instances = module_instances
        self.com_objects = com_objects or []
        self.parameter_instance_refs = parameter_instance_refs
        self.application_program_ref: str | None = None

        self.individual_address = (
            f"{self.area_address}.{self.line_address}.{self.address}"
        )
        self.product_name: str = ""  # translatable name for specific product
        self.hardware_name: str = ""  # untranslatable name from hardware.xml
        self.hardware_id: str = ""  # "Id" of the product's Hardware element
        self.space_id: str | None = None  # "Id" of the first space listing the device
        self.trade_id: str | None = None  # "Id" of the first trade listing the device
        self.order_number: str = ""
        self.manufacturer_name: str = ""

    def add_additional_address(self, address: str) -> None:
        """Add an additional individual address."""
        self.additional_addresses.append(
            f"{self.line.area.address}/{self.line.address}/{address}"
        )

    def application_program_xml(self) -> str:
        """Obtain the file name to the application program XML."""
        return f"{self.manufacturer}/{self.application_program_ref}.xml"

    def module_instance_arguments(self) -> Iterator[ModuleInstanceArgument]:
        """Iterate ModuleInstance arguments."""
        for _module_instance in self.module_instances:
            yield from _module_instance.arguments

    def module_arguments(
        self, instance_ref_id: str, application: ApplicationProgram
    ) -> dict[str, str]:
        """
        Return the module argument values of an instance of the device by name.

        instance_ref_id: ref id of a com object instance or channel node,
            eg. "MD-1_M-1_MI-1_O-2-1_R-1" or "MD-1_M-1_MI-1_CH-1"

        The arguments of every module instance containing the instance apply,
        the base module first and its sub-modules overriding it. An argument
        whose value the application computes from an allocator gets the value
        allocated to the module instance. Other computed arguments - of
        sub-modules or from a base value - have no literal value: their
        placeholder stays in texts.
        """
        if not instance_ref_id.startswith("MD-"):
            return {}
        values: dict[str, str | None] = {}
        for module_instance in sorted(
            (
                module_instance
                for module_instance in self.module_instances
                if instance_ref_id.startswith(f"{module_instance.identifier}_")
            ),
            key=lambda module_instance: len(module_instance.identifier),
        ):
            for argument in module_instance.arguments:
                numeric_arg = application.numeric_args.get(argument.ref_id)
                if numeric_arg is None or (
                    numeric_arg.allocator_ref_id is None
                    and numeric_arg.base_value is None
                ):
                    values[argument.name] = argument.value
                else:
                    values[argument.name] = _allocated_argument_value(
                        module_instance,
                        argument,
                        numeric_arg,
                        application,
                        f"{self.application_program_ref}_",
                    )
        return {name: value for name, value in values.items() if value is not None}

    def folders(self) -> Iterator[FolderNode]:
        """Iterate all folders of the GroupObjectTree, regardless of their depth."""

        def _iter_folders(
            nodes: list[ChannelNode | FolderNode],
        ) -> Iterator[FolderNode]:
            for node in nodes:
                if isinstance(node, FolderNode):
                    yield node
                yield from _iter_folders(node.nodes)

        yield from _iter_folders(self.group_object_tree)

    def merge_application_program_info(self, application: ApplicationProgram) -> None:
        """Merge items with their parent objects from the application program."""
        for argument in self.module_instance_arguments():
            argument.name = application.module_def_arguments[argument.ref_id].name
            argument.allocates = application.module_def_arguments[
                argument.ref_id
            ].allocates

        for com_instance in self.com_object_instance_refs:
            com_instance.merge_application_program_info(
                application,
                self.parameter_instance_refs,
                self.module_arguments(com_instance.ref_id, application),
            )
            com_instance.apply_module_base_number_argument(
                module_instances=self.module_instances,
                application=application,
            )

        for channel in self.channels:
            module_arguments = self.module_arguments(channel.ref_id, application)
            channel.resolve_channel_attributes(
                device_instance=self,
                application=application,
                module_arguments=module_arguments,
            )
            channel.resolve_channel_module_placeholders(module_arguments)

        for folder in self.folders():
            folder.resolve_folder_attributes(
                device_instance=self,
                application=application,
                module_arguments=self.module_arguments(folder.ref_id, application),
            )

    def __str__(self) -> str:
        """Return string representation."""
        return (
            "DeviceInstance("
            f'"{self.individual_address} {self.manufacturer_name} - {self.product_name}" '
            f'Id="{self.identifier}" Puid="{self.project_uid}" '
            f'ApplicationProgram="{self.application_program_ref}")'
        )


@dataclass
class ChannelNode:
    """Class that represents a Node with Type Channel."""

    ref_id: str  # name="RefId" type="knx:RELIDREF" use="required"
    name: str  # name="Text" type="xs:string" use="optional"
    group_object_instances: list[
        str
    ]  # name="GroupObjectInstances" type="knx:RELIDREFS" use="optional"
    functional_blocks: list[str] | None = None
    # child nodes - folders structuring the channel
    nodes: list[ChannelNode | FolderNode] = field(default_factory=list)

    def resolve_channel_attributes(
        self,
        device_instance: DeviceInstance,
        application: ApplicationProgram,
        module_arguments: dict[str, str],
    ) -> None:
        """
        Resolve the channel attributes from device instance infos.

        Replace TextParameter values in channel names with the
        actual values of the parameter instances - after the module
        arguments, which a text parameter default may contain.
        """

        application_channel_id = util.strip_module_instance(self.ref_id, search_id="CH")
        try:
            application_channel = application.channels[
                f"{device_instance.application_program_ref}_{application_channel_id}"
            ]
        except KeyError:
            _LOGGER.warning(
                "ApplicationProgramChannel with id %s not found for ChannelNode %s (%s) of %s",
                application_channel_id,
                self.ref_id,
                self.name,
                device_instance,
            )
            return

        if not self.name:
            if application_channel.text and application_channel.text_parameter_ref_id:
                parameter_instance_ref = util.text_parameter_insert_module_instance(
                    instance_ref=self.ref_id,
                    instance_next_id="CH",
                    text_parameter_ref_id=application_channel.text_parameter_ref_id,
                )
                try:
                    parameter = device_instance.parameter_instance_refs[
                        parameter_instance_ref
                    ]
                except KeyError:
                    _LOGGER.debug(
                        "ParameterInstanceRef %s not found for Channel %s of %s",
                        parameter_instance_ref,
                        self.ref_id,
                        device_instance,
                    )
                    parameter = None

                self.name = (
                    util.text_parameter_template_replace(
                        util.module_argument_replace(
                            application_channel.text, module_arguments
                        ),
                        parameter,
                    )
                    or application_channel.name
                )
            else:
                self.name = application_channel.text or application_channel.name

        # TODO: check xsd (>=23) if ChannelNode can have its own Semantics attribute containing functional blocks
        self.functional_blocks = application_channel.semantics

    def resolve_channel_module_placeholders(
        self, module_arguments: dict[str, str]
    ) -> None:
        """Replace module placeholders in the channel name with module instance argument values."""
        self.name = util.module_argument_replace(self.name, module_arguments)


@dataclass
class FolderNode:
    """
    Class that represents a Node with Type Folder.

    Folders structure the communication objects of a device or a channel in
    the GroupObjectTree. They originate from ParameterBlocks of the application
    program having `ShowInComObjectTree` set.
    """

    ref_id: str  # name="RefId" type="knx:RELIDREF" use="required"
    name: str  # name="Text" type="xs:string" use="optional"
    group_object_instances: list[
        str
    ]  # name="GroupObjectInstances" type="knx:RELIDREFS" use="optional"
    nodes: list[ChannelNode | FolderNode] = field(default_factory=list)

    def resolve_folder_attributes(
        self,
        device_instance: DeviceInstance,
        application: ApplicationProgram,
        module_arguments: dict[str, str],
    ) -> None:
        """
        Resolve the folder name from device instance and application infos.

        Use the text of the applications ParameterBlock if the node has none.
        Replace module argument placeholders and the TextParameter template in
        the name with the actual values of the device instance - the module
        arguments first, as a text parameter default may contain them.
        """
        parameter_block = application.parameter_blocks.get(
            f"{device_instance.application_program_ref}_"
            f"{util.strip_module_instance(self.ref_id, search_id='PB')}"
        )
        if not self.name and parameter_block is not None:
            self.name = parameter_block.text or parameter_block.name or ""

        if "{{" in self.name:
            self.name = util.module_argument_replace(self.name, module_arguments)
            parameter: ParameterInstanceRef | None = None
            if parameter_block is not None and parameter_block.text_parameter_ref_id:
                parameter = device_instance.parameter_instance_refs.get(
                    util.text_parameter_insert_module_instance(
                        instance_ref=self.ref_id,
                        instance_next_id="PB",
                        text_parameter_ref_id=parameter_block.text_parameter_ref_id,
                    )
                )
            # "{{0}}" or "{{0:default}}" - falls back to the default without a parameter
            self.name = util.text_parameter_template_replace(self.name, parameter)
        if not self.name.strip() and parameter_block is not None:
            # eg. a text of only "{{0}}" without a parameter instance in the project,
            # like channels falling back to the name of the application channel
            self.name = parameter_block.name or ""


@dataclass
class ModuleInstance:
    """Class that represents a ModuleInstance."""

    identifier: str  # MD-4_M-15_MI-2 / MD-4_M-15_MI-2_SM-1_M-1_MI-2-1-2
    ref_id: str  # MD-<int>_M-<int>
    arguments: list[ModuleInstanceArgument]

    module_def_id: str = field(init=False)  # MD-<int>
    # MD-<int>_M-<int>_MI-<int> if SubModule - reference may contain base values for arguments
    base_module: str | None = field(init=False)
    # ModuleDefUniqueNumber with SubModule id if present (used in result json)
    definition_id: str = field(init=False)  # MD-<int>[_SM-<int>]

    def __post_init__(self) -> None:
        """Set is_submodule based on the identifier."""
        self.module_def_id = self.ref_id.split("_", maxsplit=1)[0]
        _submodule_match = re.search(r"(_SM-[^_]+)", self.identifier)
        if _submodule_match is not None:
            self.base_module = f"{self.identifier.split('_SM-', maxsplit=1)[0]}"
            self.definition_id = f"{self.module_def_id}{_submodule_match.group()}"
        else:
            self.base_module = None
            self.definition_id = self.module_def_id

    def complete_arguments_ref_id(self, application_program_ref: str) -> None:
        """Prepend the ref_id with the application program ref."""
        for arg in self.arguments:
            arg.complete_ref_id(application_program_ref, self.module_def_id)


@dataclass
class ModuleInstanceArgument:
    """Class that represents a ModuleInstance Argument."""

    ref_id: str
    value: str
    # resolved from application by `ref_id` ModuleDefs/ModuleDef/Arguments/Argument
    name: str = ""  # "Name" type="knx:Identifier50_t" use="required"
    allocates: int | None = None  # "Allocates" type="xs:unsignedLong" use="optional"

    def complete_ref_id(self, application_program_ref: str, module_def_id: str) -> None:
        """Prepend the ref_id with the application program ref."""
        if self.ref_id.startswith("SM-"):  # SubModule
            self.ref_id = f"{application_program_ref}_{module_def_id}_{self.ref_id}"
        else:
            self.ref_id = f"{application_program_ref}_{self.ref_id}"


def _allocated_argument_value(
    module_instance: ModuleInstance,
    argument: ModuleInstanceArgument,
    numeric_arg: ModuleDefinitionNumericArg,
    application: ApplicationProgram,
    application_program_id_prefix: str,
) -> str | None:
    """
    Return the value an allocator assigns to an argument of a module instance.

    Projects may store the allocated number in the instance argument (ETS 6
    does), which is used as is. Otherwise the argument names the allocator
    ("L-3"): every instance of a module gets `Allocates` values of it, in the
    order of the instances, starting at the allocators "Start". This only holds
    while a single Module element draws from the allocator: when several do
    (eg. one Module per page of controls), how ETS numbers the instances across
    them is unknown, so the value is not resolved. Arguments of sub-modules and
    from a base value are not resolved either: None.
    """
    if module_instance.base_module is not None or numeric_arg.base_value is not None:
        # a sub-module argument or an offset to a base value, also when a number
        return None
    if argument.value.isdigit():
        return argument.value
    allocator_id = f"{application_program_id_prefix}{argument.value}"
    if (
        numeric_arg.allocator_ref_id is None
        or argument.allocates is None
        or application.allocator_modules.get(allocator_id) != 1
        or (allocator := application.allocators.get(allocator_id)) is None
    ):
        return None
    module_instance_index = module_instance.identifier.rsplit("_MI-", maxsplit=1)[1]
    if not module_instance_index.isdigit():
        return None
    return str(allocator.start + argument.allocates * (int(module_instance_index) - 1))


@dataclass
class ComObjectInstanceRef:
    """Class that represents a ComObjectInstanceRef instance."""

    identifier: str | None  # "Id" - xs:ID
    # "RefId" - knx:RELIDREF - required - points to a ComObjectRef Id
    # initially stripped by the devices application_program_ref
    ref_id: str
    text: str | None  # "Text"
    function_text: str | None  # "FunctionText"
    read_flag: bool | None  # "ReadFlag" - knx:Enable_t
    write_flag: bool | None  # "WriteFlag" - knx:Enable_t
    communication_flag: bool | None  # "CommunicationFlag" - knx:Enable_t
    transmit_flag: bool | None  # "TransmitFlag" - knx:Enable_t
    update_flag: bool | None  # "UpdateFlag" - knx:Enable_t
    read_on_init_flag: bool | None  # "ReadOnInitFlag" - knx:Enable_t
    datapoint_types: list[DPTType]  # "DataPointType" - knx:IDREFS
    description: str | None  # "Description" - language dependent
    channel: str | None  # "ChannelId" - knx:IDREFS
    links: list[str]  # "Links" - knx:RELIDREFS (always a list; empty when link-less)
    priority: str | None = None  # "Priority" - knx:ComObjectPriority_t

    # resolved via Hardware.xml from the containing DeviceInstance
    application_program_id_prefix: str = (
        ""  # empty string for ETS 4 since it doesn't use prefix
    )
    com_object_ref_id: str | None = None

    # only available form ComObject and ComObjectRef
    name: str | None = None
    object_size: str | None = None
    # only available from ComObjectRef  # TODO: verify in xsd
    dpas: list[str] | None = None
    # only available form ComObject
    base_number_argument_ref: str | None = None  # optional in ComObject
    number: int | None = None  # required in ComObject
    # assigned when module arguments are applied
    module: ModuleInstanceInfos | None = None
    # the parameter instance filling "{{0}}" of the text: from the TextParameterRefId
    # of the ComObjectRef, with a value of None when the project keeps the default
    text_parameter: ParameterInstanceRef | None = None

    def resolve_com_object_ref_id(
        self, application_program_ref: str, knx_proj_contents: KNXProjContents
    ) -> None:
        """Prepend the ref_id with the application program ref."""
        if knx_proj_contents.is_ets4_project() and self.ref_id.startswith(
            application_program_ref
        ):
            # ETS4 doesn't use shortened ref_id and I think it doesn't support modules at all
            self.com_object_ref_id = self.ref_id
            return

        ref_id = util.strip_module_instance(self.ref_id, search_id="O")
        self.application_program_id_prefix = f"{application_program_ref}_"
        self.com_object_ref_id = f"{application_program_ref}_{ref_id}"

    def merge_application_program_info(
        self,
        application: ApplicationProgram,
        parameters: dict[str, ParameterInstanceRef],
        module_arguments: dict[str, str],
    ) -> None:
        """
        Fill missing information with information parsed from the application program.

        module_arguments: values of the module arguments the texts may hold
            (`DeviceInstance.module_arguments`), replaced in name, text and
            function text - also in those of the project, also when the
            application program does not resolve the instance.
        """
        if self.name is not None:
            self.name = util.module_argument_replace(self.name, module_arguments)
        if self.text is not None:
            self.text = util.module_argument_replace(self.text, module_arguments)
        if self.function_text is not None:
            self.function_text = util.module_argument_replace(
                self.function_text, module_arguments
            )
        if self.com_object_ref_id is None:
            _LOGGER.warning(
                "ComObjectInstanceRef %s has no ComObjectRefId",
                self.identifier,
            )
            return
        # A com object instance without group address links is kept (it is still an
        # instantiated object of the device), but such an object can carry a RefId that
        # does not resolve in the application program (module-instance stripping edge
        # cases, template objects). Degrade to a warning instead of aborting the whole
        # project parse: the object stays, only its merged application info is missing.
        com_object_ref = application.com_object_refs.get(self.com_object_ref_id)
        if com_object_ref is None:
            _LOGGER.warning(
                "ComObjectInstanceRef %s references unknown ComObjectRef %s",
                self.identifier,
                self.com_object_ref_id,
            )
            return
        if (
            parameter_ref_id := com_object_ref.text_parameter_instance_ref_id(
                self.ref_id
            )
        ) is not None:
            self.text_parameter = parameters.get(
                parameter_ref_id
            ) or ParameterInstanceRef(ref_id=parameter_ref_id, value=None)
        self._merge_from_parent_object(com_object_ref, parameters, module_arguments)

        com_object = application.com_objects.get(com_object_ref.ref_id)
        if com_object is None:
            _LOGGER.warning(
                "ComObjectRef %s references unknown ComObject %s",
                self.com_object_ref_id,
                com_object_ref.ref_id,
            )
        else:
            self._merge_from_parent_object(com_object, parameters, module_arguments)

    def _merge_from_parent_object(
        self,
        com_object: ComObject | ComObjectRef,
        parameters: dict[str, ParameterInstanceRef],
        module_arguments: dict[str, str],
    ) -> None:
        """Fill missing information with information parsed from the application program."""
        if self.name is None and com_object.name is not None:
            self.name = util.module_argument_replace(com_object.name, module_arguments)
        if self.text is None:
            # the text parameter template replaces module arguments itself
            text = (
                com_object.com_object_ref_text_with_paramter(
                    com_object_instance_ref_id=self.ref_id,
                    instance_parameters=parameters,
                    module_arguments=module_arguments,
                )
                if isinstance(com_object, ComObjectRef)
                else None
            )
            if not text:
                text = (
                    util.module_argument_replace(com_object.text, module_arguments)
                    if com_object.text is not None
                    else None
                )
            self.text = text
        if self.function_text is None and com_object.function_text is not None:
            self.function_text = util.module_argument_replace(
                com_object.function_text, module_arguments
            )
        if self.object_size is None:
            self.object_size = com_object.object_size
        if self.read_flag is None:
            self.read_flag = com_object.read_flag
        if self.write_flag is None:
            self.write_flag = com_object.write_flag
        if self.communication_flag is None:
            self.communication_flag = com_object.communication_flag
        if self.transmit_flag is None:
            self.transmit_flag = com_object.transmit_flag
        if self.update_flag is None:
            self.update_flag = com_object.update_flag
        if self.read_on_init_flag is None:
            self.read_on_init_flag = com_object.read_on_init_flag
        if self.priority is None:
            self.priority = com_object.priority
        if not self.datapoint_types:
            self.datapoint_types = com_object.datapoint_types
        if isinstance(com_object, ComObject):
            self.number = com_object.number
            self.base_number_argument_ref = com_object.base_number_argument_ref
        # TODO: verify in xsd if ComObject could have Semantics containing dpas too
        if isinstance(com_object, ComObjectRef):
            self.dpas = com_object.semantics

    def apply_module_base_number_argument(
        self,
        module_instances: list[ModuleInstance],
        application: ApplicationProgram,
    ) -> None:
        """Apply module argument of base number."""
        if (
            self.base_number_argument_ref is None
            or not self.ref_id.startswith("MD-")
            or self.number is None  # only for type safety
        ):
            return

        def _parse_base_number_argument(
            module_instance: ModuleInstance,
            base_number_argument_ref: str,
        ) -> int:
            """Parse the argument value."""
            # there are 2 ways to get the base number
            # 1. from the module instance arguments value "ObjNumberBase" directly
            # 2. from the module defs allocator - adding the "Start" value to
            #   (the modules index - 1) * allocator size
            #   in this case the module instance argument value is the reference part
            #   of the allocator id ("L-1") - at least in the application tested (MDT Dali 64)
            #
            #   for SubModules the NumericArg item may use a BaseValue reference to an
            #   Argument of the base ModuleDef containing the base value for all its SubModules
            result = 0
            try:
                base_number_argument = next(
                    arg
                    for arg in module_instance.arguments
                    if arg.ref_id == base_number_argument_ref
                )
            except StopIteration:
                raise UnexpectedDataError(
                    f"Base number argument {base_number_argument_ref} not found for "
                    f"ComObjectInstanceRef {self.ref_id=} {self.text=} "
                    f"of application {self.application_program_id_prefix}",
                ) from None

            try:
                # path (1) if value is a number, we are done
                # base module value should already be included
                return int(base_number_argument.value)
            except ValueError:
                # path (2) value is a reference to an Allocator
                if module_instance.base_module:
                    # recurse to get the base number from the base module (for SubModule value)
                    num_arg = application.numeric_args.get(base_number_argument.ref_id)
                    if (
                        num_arg is not None
                        and (base_value_ref := num_arg.base_value) is not None
                    ):
                        try:
                            base_module = next(
                                mi
                                for mi in module_instances
                                if mi.identifier == module_instance.base_module
                            )
                        except StopIteration:
                            raise UnexpectedDataError(
                                f"Base ModuleInstance {module_instance.base_module} not found for "
                                f"ComObjectInstanceRef {self.ref_id=} {self.text=} "
                                f"of application {self.application_program_id_prefix}",
                            ) from None
                        result += _parse_base_number_argument(
                            module_instance=base_module,
                            base_number_argument_ref=base_value_ref,
                        )
                return result + self._base_number_from_allocator(
                    module_instance, base_number_argument, application.allocators
                )

        try:
            _module_instance = next(
                mi
                for mi in module_instances
                if self.ref_id.startswith(f"{mi.identifier}_")
            )
        except StopIteration:
            raise UnexpectedDataError(
                f"ModuleInstance not found for ComObjectInstanceRef {self.ref_id=} {self.text=} "
                f"of application {self.application_program_id_prefix}",
            ) from None

        com_object_number = self.number
        self.number += _parse_base_number_argument(
            _module_instance, self.base_number_argument_ref
        )
        self.module = ModuleInstanceInfos(
            definition=_module_instance.definition_id,
            root_number=com_object_number,
        )

    def _base_number_from_allocator(
        self,
        module_instance: ModuleInstance,
        base_number_argument: ModuleInstanceArgument,
        application_allocators: dict[str, Allocator],
    ) -> int:
        """Apply base number from allocator."""
        try:
            allocator_object_base = next(
                allocator
                for allocator in application_allocators.values()
                if allocator.identifier
                == self.application_program_id_prefix + base_number_argument.value
            )
        except StopIteration:
            raise UnexpectedDataError(
                f"Allocator with identifier {base_number_argument.value} not found for "
                f"ComObjectInstanceRef {self.ref_id=} {self.text=} "
                f"of application {self.application_program_id_prefix}",
            ) from None
        if (allocator_size := base_number_argument.allocates) is None:
            _LOGGER.warning(
                "Base number allocator size not found for %s. Base number argument: %s",
                self.identifier,
                base_number_argument,
            )
            return 0
        # the index of the instance drawing from the allocator - for a sub-module
        # its own ("MI-1-1-2": 2), not the one of the module it is part of
        module_instance_index = int(
            module_instance.identifier.rsplit("_MI-", maxsplit=1)[1].rsplit(
                "-", maxsplit=1
            )[-1]
        )
        return allocator_object_base.start + (
            allocator_size * (module_instance_index - 1)
        )


@dataclass
class ParameterInstanceRef:
    """ParameterInstanceRef."""

    ref_id: str
    value: str | None


@dataclass
class ApplicationProgram:
    """Class that represents an ApplicationProgram instance."""

    com_objects: dict[str, ComObject]  # {Id: ComObject}
    com_object_refs: dict[str, ComObjectRef]  # {Id: ComObjectRef}
    allocators: dict[str, Allocator]  # {Id: Allocator}
    module_def_arguments: dict[str, ModuleDefinitionArgumentInfo]  # {Id: ...}
    numeric_args: dict[str, ModuleDefinitionNumericArg]  # {RefId: ...}
    channels: dict[str, ApplicationProgramChannel]  # {Id: ApplicationProgramChannel}
    # only ParameterBlocks referenced by folders of the devices GroupObjectTrees
    parameter_blocks: dict[str, ApplicationProgramParameterBlock] = field(
        default_factory=dict
    )  # {Id: ApplicationProgramParameterBlock}
    # number of Module elements whose arguments draw from an allocator
    allocator_modules: dict[str, int] = field(default_factory=dict)  # {Id: count}


@dataclass
class Allocator:
    """Allocator."""

    identifier: str
    name: str
    start: int
    end: int


@dataclass
class ModuleDefinitionArgumentInfo:
    """Module Definition Argument."""

    name: str = ""
    allocates: int | None = None


@dataclass
class ModuleDefinitionNumericArg:
    """Module Definition Numeric Argument."""

    # shortened version (MD-<int>_L-<int>) should be Value in 0.xml ModuleInstanceArgument (at least with ETS 5)
    allocator_ref_id: str | None
    # if allocator_ref_id is not used, this is 0.xml ModuleInstanceArgument Value
    value: int | None
    # RefId to Argument (<application>_MD-<int>_A-<int>) - Base value for arguments used in SubModules
    base_value: str | None


@dataclass
class ApplicationProgramParameterBlock:
    """ParameterBlock of an application program - holds the name of a folder."""

    __slots__ = (
        "identifier",
        "name",
        "text",
        "text_parameter_ref_id",
    )

    identifier: str  # name="Id" type="xs:ID" use="required"
    name: str | None  # name="Name" type="knx:String255_t" use="optional"
    text: (
        str | None
    )  # name="Text" type="knx:LanguageDependentString255_t" use="optional"
    text_parameter_ref_id: (
        str | None
    )  # name="TextParameterRefId" type="knx:IDREF" use="optional"


@dataclass
class ApplicationProgramChannel:
    """ApplicationProgramChannel."""

    __slots__ = (
        "identifier",
        "name",
        "number",
        "semantics",
        "text",
        "text_parameter_ref_id",
    )

    identifier: str  # name="Id" type="xs:ID" use="required"
    text: (
        str | None
    )  # name="Text" type="knx:LanguageDependentString255_t" use="optional"
    text_parameter_ref_id: (
        str | None
    )  # name="TextParameterRefId" type="knx:RELIDREF" use="optional"
    name: str  # name="Name" type="knx:String255_t" use="required"
    number: str  # name="Number" type="knx:String50_t" use="required"
    semantics: list[str] | None  # name="Semantics" use="optional"


@dataclass
class ComObject:
    """Class that represents a ComObject instance."""

    __slots__ = (
        "base_number_argument_ref",
        "communication_flag",
        "datapoint_types",
        "function_text",
        "identifier",
        "name",
        "number",
        "object_size",
        "priority",
        "read_flag",
        "read_on_init_flag",
        "text",
        "transmit_flag",
        "update_flag",
        "write_flag",
    )

    # all items required in the XML
    identifier: str  # "Id" - xs:ID
    name: str  # "Name"
    text: str  # "Text" - language dependent
    number: int  # "Number" - xs:unsignedInt
    function_text: str  # "FunctionText" - language dependent
    object_size: str  # "ObjectSize" - knx:ComObjectSize_t
    read_flag: bool  # "ReadFlag" - knx:Enable_t
    write_flag: bool  # "WriteFlag" - knx:Enable_t
    communication_flag: bool  # "CommunicationFlag" - knx:Enable_t
    transmit_flag: bool  # "TransmitFlag" - knx:Enable_t
    update_flag: bool  # "UpdateFlag" - knx:Enable_t
    read_on_init_flag: bool  # "ReadOnInitFlag" - knx:Enable_t
    priority: str  # "Priority" - knx:ComObjectPriority_t - optional, default "Low"
    datapoint_types: list[DPTType]  # "DataPointType" - knx:IDREFS - optional
    # "BaseNumber" - knx:IDREF - optional - schema version >= 20
    # ModuleArgument identifier that holds value to add for
    # communication object number of ComObjectInstanceRef
    base_number_argument_ref: str | None


@dataclass
class ComObjectRef:
    """Class that represents a ComObjectRef instance."""

    __slots__ = (
        "communication_flag",
        "datapoint_types",
        "function_text",
        "identifier",
        "name",
        "object_size",
        "priority",
        "read_flag",
        "read_on_init_flag",
        "ref_id",
        "semantics",
        "text",
        "text_parameter_ref_id",
        "transmit_flag",
        "update_flag",
        "write_flag",
    )

    identifier: str  # "Id" - xs:ID - required
    ref_id: str  # "RefId" - knx:IDREF - required - points to a ComObject Id
    name: str | None  # "Name"
    text: str | None  # "Text" - language dependent
    function_text: str | None  # "FunctionText" - language dependent
    object_size: str | None  # "ObjectSize" - knx:ComObjectSize_t
    read_flag: bool | None  # "ReadFlag" - knx:Enable_t
    write_flag: bool | None  # "WriteFlag" - knx:Enable_t
    communication_flag: bool | None  # "CommunicationFlag" - knx:Enable_t
    transmit_flag: bool | None  # "TransmitFlag" - knx:Enable_t
    update_flag: bool | None  # "UpdateFlag" - knx:Enable_t
    read_on_init_flag: bool | None  # "ReadOnInitFlag" - knx:Enable_t
    priority: str | None  # "Priority" - knx:ComObjectPriority_t
    datapoint_types: list[DPTType]  # "DataPointType" - knx:IDREFS
    text_parameter_ref_id: str | None  #  type="knx:IDREF" use="optional"
    semantics: list[str] | None  # "Semantics" - optional

    def text_parameter_instance_ref_id(
        self, com_object_instance_ref_id: str
    ) -> str | None:
        """Return the id of the parameter instance filling "{{0}}" of an instance's text."""
        if not self.text_parameter_ref_id:
            return None
        return util.text_parameter_insert_module_instance(
            instance_ref=com_object_instance_ref_id,
            instance_next_id="O",
            text_parameter_ref_id=self.text_parameter_ref_id,
        )

    def com_object_ref_text_with_paramter(
        self,
        com_object_instance_ref_id: str,
        instance_parameters: dict[str, ParameterInstanceRef],
        module_arguments: dict[str, str],
    ) -> str | None:
        """Return the text with module arguments and text parameter replaced, if it has a parameter."""
        parameter_instance_ref = self.text_parameter_instance_ref_id(
            com_object_instance_ref_id
        )
        if not self.text or parameter_instance_ref is None:
            return None
        parameter = instance_parameters.get(parameter_instance_ref)
        if parameter is None:
            _LOGGER.debug(
                "ParameterInstanceRef %s for ComObjectRef %s not found.",
                parameter_instance_ref,
                self.identifier,
            )
        return util.text_parameter_template_replace(
            util.module_argument_replace(self.text, module_arguments),
            parameter=parameter,
        )


@dataclass
class KNXMasterData:
    """KNX Master data needed for parsing other project files."""

    function_type_names: dict[str, str]
    manufacturer_names: dict[str, str]
    space_usage_mapping: dict[str, str]
    translations: TranslationsType

    def _get_translation_item(
        self, ref_id: str, attribute_name: str = "Text"
    ) -> str | None:
        """Get translation item from the translations dict."""
        if self.translations:
            try:
                return self.translations[ref_id][attribute_name]
            except KeyError:
                return None
        return None

    def get_function_type_name(self, function_type_id: str) -> str:
        """Get space usage name from space usage id."""
        if translated := self._get_translation_item(function_type_id):
            return translated
        return self.function_type_names.get(function_type_id, "")

    def get_space_usage_name(self, space_usage_id: str) -> str:
        """Get space usage name from space usage id."""
        if translated := self._get_translation_item(space_usage_id):
            return translated
        return self.space_usage_mapping.get(space_usage_id, "")


@dataclass
class XMLSpace:
    """A space in the location XML."""

    identifier: str
    name: str
    space_type: SpaceType
    usage_id: str | None  # SU-<int> resolved from knx_master.xml (with translation)
    usage_text: str  # default to "" - translated
    number: str  # default to ""
    description: str  # default to ""
    project_uid: int | None
    spaces: list[XMLSpace]
    devices: list[str]  # [DeviceInstance.individual_address]
    functions: list[str]
    comment: str = ""


@dataclass
class XMLTrade:
    """A trade in the trades XML."""

    identifier: str
    name: str
    number: str  # default to ""
    description: str  # default to ""
    project_uid: int | None
    trades: list[XMLTrade]
    devices: list[str]  # [DeviceInstance.individual_address]


@dataclass
class XMLFunction:
    """A functions in the space XML."""

    function_type: str
    group_addresses: list[XMLGroupAddressRef]
    identifier: str
    name: str
    project_uid: int | None
    space_id: str
    usage_text: str
    number: str = ""
    description: str = ""
    comment: str = ""


@dataclass
class XMLGroupAddressRef:
    """A GroupAddressRef in the functions XML."""

    address: str
    identifier: str
    name: str
    project_uid: int | None
    ref_id: str
    role: str


@dataclass
class Product:
    """Model a Product of a manufacturer's Hardware.xml."""

    identifier: str  # "Id", e.g. M-0083_H-136-5-O0072_P-SCN.2DIP100.2E03
    text: str  # "Text", translated if the project language has a translation
    order_number: str  # "OrderNumber"
    hardware_name: str = ""  # "Name" of the parent Hardware element (untranslated)
    hardware_id: str = ""  # "Id" of the parent Hardware element


HardwareToPrograms = dict[str, str]


@dataclass
class XMLProjectInformation:
    """Model a ProjectInformation instance."""

    # ProjectInformation tag is not required in XSD, thus everything is optional
    project_id: str = ""
    name: str = ""
    last_modified: str | None = None
    project_start: str | None = None
    project_end: str | None = None
    project_number: str = ""
    contract_number: str = ""
    comment: str = ""
    group_address_style: GroupAddressStyle = GroupAddressStyle.THREELEVEL
    guid: str | None = ""
    created_by: str = ""
    schema_version: str = ""
    tool_version: str = ""
