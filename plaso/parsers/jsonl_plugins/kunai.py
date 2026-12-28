"""JSON-L parser plugin for Kunai log files."""

import json

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.containers import events
from plaso.parsers import jsonl_parser
from plaso.parsers.jsonl_plugins import interface


class KunaiEventData(events.EventData):
    """Kunai event data.

    This is the generic event data, used for Kunai events that have no dedicated
    event data class, and the base of the event specific event data classes.

    Attributes:
      ancestors (str): '|' separated paths of the ancestors of the process.
      batch_identifier (int): identifier of the batch the event was part of.
      command_line (str): command line of the process.
      container_name (str): name of the container the event happened in.
      container_type (str): type of the container the event happened in.
      data (str): JSON serialized event specific data, only set for events without
          a dedicated event data class.
      detection_iocs (list[str]): indicators of compromise that matched the event.
      detection_rules (list[str]): names of the detection rules that matched the
          event.
      detection_severity (int): severity of the detection.
      detection_tags (list[str]): tags of the detection rules that matched the
          event.
      detection_techniques (list[str]): technique identifiers of the detection.
      event_identifier (int): Kunai identifier of the type of event.
      event_name (str): Kunai name of the type of event.
      event_uuid (str): unique identifier of the event.
      executable (str): path of the executable of the process.
      filter_actions (list[str]): actions of the Kunai rules that matched the event.
      filter_rules (list[str]): names of the Kunai rules that matched the event.
      filter_tags (list[str]): tags of the Kunai rules that matched the event.
      group_identifier (int): identifier (GID) of the group of the process.
      group_name (str): name of the group of the process.
      host_identifier (str): unique identifier of the host.
      hostname (str): name of the host.
      mount_namespace (int): identifier of the mount namespace of the process.
      parent_group_identifier (int): identifier (GID) of the group of the parent
          process.
      parent_group_name (str): name of the group of the parent process.
      parent_process_guuid (str): global unique identifier of the parent process.
      parent_process_identifier (int): identifier (PID) of the parent process.
      parent_process_name (str): name of the parent process.
      parent_thread_group_identifier (int): identifier (TGID) of the parent process.
      parent_user_identifier (int): identifier (UID) of the user of the parent
          process.
      parent_username (str): name of the user of the parent process.
      process_guuid (str): global unique identifier of the process.
      process_identifier (int): identifier (PID) of the process.
      process_name (str): name of the process.
      recorded_time (dfdatetime.DateTimeValues): date and time the event was
          recorded.
      thread_group_identifier (int): identifier (TGID) of the process.
      user_identifier (int): identifier (UID) of the user of the process.
      username (str): name of the user of the process.
    """

    DATA_TYPE = "kunai:event"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.ancestors = None
        self.batch_identifier = None
        self.command_line = None
        self.container_name = None
        self.container_type = None
        self.data = None
        self.detection_iocs = None
        self.detection_rules = None
        self.detection_severity = None
        self.detection_tags = None
        self.detection_techniques = None
        self.event_identifier = None
        self.event_name = None
        self.event_uuid = None
        self.executable = None
        self.filter_actions = None
        self.filter_rules = None
        self.filter_tags = None
        self.group_identifier = None
        self.group_name = None
        self.host_identifier = None
        self.hostname = None
        self.mount_namespace = None
        self.parent_group_identifier = None
        self.parent_group_name = None
        self.parent_process_guuid = None
        self.parent_process_identifier = None
        self.parent_process_name = None
        self.parent_thread_group_identifier = None
        self.parent_user_identifier = None
        self.parent_username = None
        self.process_guuid = None
        self.process_identifier = None
        self.process_name = None
        self.recorded_time = None
        self.thread_group_identifier = None
        self.user_identifier = None
        self.username = None


class KunaiExecveEventData(KunaiEventData):
    """Kunai execve (program execution) event data.

    Attributes:
      executable_hash_error (str): error that prevented hashing the executable.
      executable_md5_hash (str): MD5 hash of the executable.
      executable_sha1_hash (str): SHA-1 hash of the executable.
      executable_sha256_hash (str): SHA-256 hash of the executable.
      executable_sha512_hash (str): SHA-512 hash of the executable.
      executable_size (int): size of the executable, in bytes.
      parent_command_line (str): command line of the parent process.
      parent_executable (str): path of the executable of the parent process.
    """

    DATA_TYPE = "kunai:execve"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.executable_hash_error = None
        self.executable_md5_hash = None
        self.executable_sha1_hash = None
        self.executable_sha256_hash = None
        self.executable_sha512_hash = None
        self.executable_size = None
        self.parent_command_line = None
        self.parent_executable = None


class KunaiExecveScriptEventData(KunaiExecveEventData):
    """Kunai execve_script (script execution) event data.

    Here the executable is the script and the interpreter is the program that
    runs it.

    Attributes:
      interpreter_hash_error (str): error that prevented hashing the interpreter.
      interpreter_md5_hash (str): MD5 hash of the interpreter.
      interpreter_path (str): path of the interpreter.
      interpreter_sha1_hash (str): SHA-1 hash of the interpreter.
      interpreter_sha256_hash (str): SHA-256 hash of the interpreter.
      interpreter_sha512_hash (str): SHA-512 hash of the interpreter.
      interpreter_size (int): size of the interpreter, in bytes.
    """

    DATA_TYPE = "kunai:execve_script"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.interpreter_hash_error = None
        self.interpreter_md5_hash = None
        self.interpreter_path = None
        self.interpreter_sha1_hash = None
        self.interpreter_sha256_hash = None
        self.interpreter_sha512_hash = None
        self.interpreter_size = None


class KunaiConnectEventData(KunaiEventData):
    """Kunai connect (network connection) event data.

    Attributes:
      community_id (str): Community ID flow hash of the connection.
      connected (bool): True if the connection was established.
      destination_hostname (str): hostname of the destination.
      destination_ip_address (str): IP address of the destination.
      destination_is_public (bool): True if the destination IP address is public.
      destination_port (int): port of the destination.
      protocol (str): transport protocol of the socket.
      socket_domain (str): domain (address family) of the socket.
      socket_type (str): type of the socket.
      source_ip_address (str): IP address of the source.
      source_port (int): port of the source.
    """

    DATA_TYPE = "kunai:connect"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.community_id = None
        self.connected = None
        self.destination_hostname = None
        self.destination_ip_address = None
        self.destination_is_public = None
        self.destination_port = None
        self.protocol = None
        self.socket_domain = None
        self.socket_type = None
        self.source_ip_address = None
        self.source_port = None


class KunaiDNSQueryEventData(KunaiEventData):
    """Kunai dns_query event data.

    Attributes:
      community_id (str): Community ID flow hash of the query.
      dns_server_ip_address (str): IP address of the DNS server.
      dns_server_is_public (bool): True if the DNS server IP address is public.
      dns_server_port (int): port of the DNS server.
      protocol (str): transport protocol of the socket.
      query (str): name that was queried.
      response (str): response to the query.
      socket_domain (str): domain (address family) of the socket.
      socket_type (str): type of the socket.
      source_ip_address (str): IP address of the source.
      source_port (int): port of the source.
    """

    DATA_TYPE = "kunai:dns_query"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.community_id = None
        self.dns_server_ip_address = None
        self.dns_server_is_public = None
        self.dns_server_port = None
        self.protocol = None
        self.query = None
        self.response = None
        self.socket_domain = None
        self.socket_type = None
        self.source_ip_address = None
        self.source_port = None


class KunaiBPFProgramLoadEventData(KunaiEventData):
    """Kunai bpf_prog_load (eBPF program load) event data.

    Attributes:
      bpf_program_attached_function (str): kernel function the program is
          attached to.
      bpf_program_identifier (int): identifier of the eBPF program.
      bpf_program_kernel_symbol (str): kernel symbol of the eBPF program.
      bpf_program_loaded (bool): True if the program was loaded.
      bpf_program_md5_hash (str): MD5 hash of the eBPF program.
      bpf_program_name (str): name of the eBPF program.
      bpf_program_sha1_hash (str): SHA-1 hash of the eBPF program.
      bpf_program_sha256_hash (str): SHA-256 hash of the eBPF program.
      bpf_program_sha512_hash (str): SHA-512 hash of the eBPF program.
      bpf_program_size (int): size of the eBPF program, in bytes.
      bpf_program_tag (str): tag of the eBPF program.
      bpf_program_type_identifier (int): identifier of the type of eBPF program.
      bpf_program_type_name (str): name of the type of eBPF program.
      bpf_program_verified_instructions (int): number of instructions processed
          by the eBPF verifier.
    """

    DATA_TYPE = "kunai:bpf_prog_load"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.bpf_program_attached_function = None
        self.bpf_program_identifier = None
        self.bpf_program_kernel_symbol = None
        self.bpf_program_loaded = None
        self.bpf_program_md5_hash = None
        self.bpf_program_name = None
        self.bpf_program_sha1_hash = None
        self.bpf_program_sha256_hash = None
        self.bpf_program_sha512_hash = None
        self.bpf_program_size = None
        self.bpf_program_tag = None
        self.bpf_program_type_identifier = None
        self.bpf_program_type_name = None
        self.bpf_program_verified_instructions = None


class KunaiBPFSocketFilterEventData(KunaiEventData):
    """Kunai bpf_socket_filter (eBPF socket filter attach) event data.

    Attributes:
      attached (bool): True if the filter was attached to the socket.
      bpf_filter_length (int): number of instructions of the filter.
      bpf_filter_md5_hash (str): MD5 hash of the filter.
      bpf_filter_sha1_hash (str): SHA-1 hash of the filter.
      bpf_filter_sha256_hash (str): SHA-256 hash of the filter.
      bpf_filter_sha512_hash (str): SHA-512 hash of the filter.
      bpf_filter_size (int): size of the filter, in bytes.
      protocol (str): transport protocol of the socket.
      socket_domain (str): domain (address family) of the socket.
      socket_type (str): type of the socket.
    """

    DATA_TYPE = "kunai:bpf_socket_filter"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.attached = None
        self.bpf_filter_length = None
        self.bpf_filter_md5_hash = None
        self.bpf_filter_sha1_hash = None
        self.bpf_filter_sha256_hash = None
        self.bpf_filter_sha512_hash = None
        self.bpf_filter_size = None
        self.protocol = None
        self.socket_domain = None
        self.socket_type = None


class KunaiExitGroupEventData(KunaiEventData):
    """Kunai exit_group (process exit) event data.

    Attributes:
      error_code (int): error code of the exit, as recorded by Kunai.
    """

    DATA_TYPE = "kunai:exit_group"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.error_code = None


class KunaiFileCreateEventData(KunaiEventData):
    """Kunai file_create event data.

    Attributes:
      path (str): path of the file that was created.
    """

    DATA_TYPE = "kunai:file_create"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.path = None


class KunaiFileRenameEventData(KunaiEventData):
    """Kunai file_rename event data.

    Attributes:
      new_path (str): path of the file after it was renamed.
      old_path (str): path of the file before it was renamed.
    """

    DATA_TYPE = "kunai:file_rename"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.new_path = None
        self.old_path = None


class KunaiFileScanEventData(KunaiEventData):
    """Kunai file_scan event data.

    A file_scan event is the result of the scan of a file with the YARA rules
    of Kunai.

    Attributes:
      file_hash_error (str): error that occurred while hashing the file.
      file_md5_hash (str): MD5 hash of the scanned file.
      file_sha1_hash (str): SHA-1 hash of the scanned file.
      file_sha256_hash (str): SHA-256 hash of the scanned file.
      file_sha512_hash (str): SHA-512 hash of the scanned file.
      file_size (int): size of the scanned file in bytes.
      path (str): path of the scanned file.
      positives (int): number of signatures that matched the file.
      scan_error (str): error that occurred while scanning the file.
      signatures (list[str]): names of the signatures that matched the file.
      source_event_uuid (str): unique identifier of the event that triggered
          the scan.
    """

    DATA_TYPE = "kunai:file_scan"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.file_hash_error = None
        self.file_md5_hash = None
        self.file_sha1_hash = None
        self.file_sha256_hash = None
        self.file_sha512_hash = None
        self.file_size = None
        self.path = None
        self.positives = None
        self.scan_error = None
        self.signatures = None
        self.source_event_uuid = None


class KunaiFileUnlinkEventData(KunaiEventData):
    """Kunai file_unlink (file deletion) event data.

    Attributes:
      path (str): path of the file that was unlinked.
      success (bool): True if the file was unlinked.
    """

    DATA_TYPE = "kunai:file_unlink"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.path = None
        self.success = None


class KunaiKillEventData(KunaiEventData):
    """Kunai kill (signal sent to a process) event data.

    Attributes:
      signal (str): signal that was sent.
      target_command_line (str): command line of the process that was signaled.
      target_executable (str): path of the executable of the signaled process.
      target_group_identifier (int): identifier (GID) of the group of the
          signaled process.
      target_group_name (str): name of the group of the signaled process.
      target_mount_namespace (int): identifier of the mount namespace of the
          signaled process.
      target_process_guuid (str): global unique identifier of the signaled
          process.
      target_process_identifier (int): identifier (PID) of the signaled process.
      target_process_name (str): name of the signaled process.
      target_thread_group_identifier (int): identifier (TGID) of the signaled
          process.
      target_user_identifier (int): identifier (UID) of the user of the signaled
          process.
      target_username (str): name of the user of the signaled process.
    """

    DATA_TYPE = "kunai:kill"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.signal = None
        self.target_command_line = None
        self.target_executable = None
        self.target_group_identifier = None
        self.target_group_name = None
        self.target_mount_namespace = None
        self.target_process_guuid = None
        self.target_process_identifier = None
        self.target_process_name = None
        self.target_thread_group_identifier = None
        self.target_user_identifier = None
        self.target_username = None


class KunaiMmapExecEventData(KunaiEventData):
    """Kunai mmap_exec (executable file mapped into memory) event data.

    Attributes:
      mapped_hash_error (str): error that prevented hashing the mapped file.
      mapped_md5_hash (str): MD5 hash of the mapped file.
      mapped_path (str): path of the mapped file.
      mapped_sha1_hash (str): SHA-1 hash of the mapped file.
      mapped_sha256_hash (str): SHA-256 hash of the mapped file.
      mapped_sha512_hash (str): SHA-512 hash of the mapped file.
      mapped_size (int): size of the mapped file, in bytes.
    """

    DATA_TYPE = "kunai:mmap_exec"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.mapped_hash_error = None
        self.mapped_md5_hash = None
        self.mapped_path = None
        self.mapped_sha1_hash = None
        self.mapped_sha256_hash = None
        self.mapped_sha512_hash = None
        self.mapped_size = None


class KunaiMprotectExecEventData(KunaiEventData):
    """Kunai mprotect_exec (memory made executable) event data.

    Attributes:
      address (str): address of the memory, as a hexadecimal string.
      protection (str): protection flags of the memory, as a hexadecimal string.
    """

    DATA_TYPE = "kunai:mprotect_exec"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.address = None
        self.protection = None


class KunaiSendDataEventData(KunaiEventData):
    """Kunai send_data (data sent over a network socket) event data.

    Attributes:
      community_id (str): Community ID flow hash of the flow.
      data_entropy (float): entropy of the data that was sent.
      data_size (int): size of the data that was sent, in bytes.
      destination_hostname (str): hostname of the destination.
      destination_ip_address (str): IP address of the destination.
      destination_is_public (bool): True if the destination IP address is public.
      destination_port (int): port of the destination.
      protocol (str): transport protocol of the socket.
      socket_domain (str): domain (address family) of the socket.
      socket_type (str): type of the socket.
      source_ip_address (str): IP address of the source.
      source_port (int): port of the source.
    """

    DATA_TYPE = "kunai:send_data"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.community_id = None
        self.data_entropy = None
        self.data_size = None
        self.destination_hostname = None
        self.destination_ip_address = None
        self.destination_is_public = None
        self.destination_port = None
        self.protocol = None
        self.socket_domain = None
        self.socket_type = None
        self.source_ip_address = None
        self.source_port = None


class KunaiInitModuleEventData(KunaiEventData):
    """Kunai init_module (kernel module load) event data.

    Attributes:
      loaded (bool): True if the kernel module was loaded.
      module_arguments (str): arguments the kernel module was loaded with.
      module_name (str): name of the kernel module.
      syscall (str): system call used to load the kernel module.
    """

    DATA_TYPE = "kunai:init_module"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.loaded = None
        self.module_arguments = None
        self.module_name = None
        self.syscall = None


class KunaiReadConfigEventData(KunaiEventData):
    """Kunai read_config (configuration file read) event data.

    Attributes:
      path (str): path of the configuration file that was read.
    """

    DATA_TYPE = "kunai:read_config"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.path = None


class KunaiStartEventData(KunaiEventData):
    """Kunai start (Kunai started) event data.

    Attributes:
      boot_time (dfdatetime.DateTimeValues): date and time the system was booted.
      kunai_config_sha256_hash (str): SHA-256 hash of the Kunai configuration.
      kunai_executable (str): path of the Kunai executable.
      kunai_executable_hash_error (str): error that prevented hashing the Kunai
          executable.
      kunai_executable_md5_hash (str): MD5 hash of the Kunai executable.
      kunai_executable_sha1_hash (str): SHA-1 hash of the Kunai executable.
      kunai_executable_sha256_hash (str): SHA-256 hash of the Kunai executable.
      kunai_executable_sha512_hash (str): SHA-512 hash of the Kunai executable.
      kunai_executable_size (int): size of the Kunai executable, in bytes.
      kunai_version (str): version of Kunai.
      system_domain_name (str): domain name of the system.
      system_machine (str): hardware identifier of the system.
      system_name (str): name of the operating system.
      system_release (str): release of the operating system kernel.
      system_version (str): version of the operating system kernel.
      uptime (float): number of seconds the system was up.
    """

    DATA_TYPE = "kunai:start"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.boot_time = None
        self.kunai_config_sha256_hash = None
        self.kunai_executable = None
        self.kunai_executable_hash_error = None
        self.kunai_executable_md5_hash = None
        self.kunai_executable_sha1_hash = None
        self.kunai_executable_sha256_hash = None
        self.kunai_executable_sha512_hash = None
        self.kunai_executable_size = None
        self.kunai_version = None
        self.system_domain_name = None
        self.system_machine = None
        self.system_name = None
        self.system_release = None
        self.system_version = None
        self.uptime = None


class KunaiWriteCloseEventData(KunaiEventData):
    """Kunai write_close event data.

    Attributes:
      path (str): path of the file that was closed after it was written.
    """

    DATA_TYPE = "kunai:write_close"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.path = None


class KunaiWriteConfigEventData(KunaiEventData):
    """Kunai write_config (configuration file write) event data.

    Attributes:
      path (str): path of the configuration file that was written.
    """

    DATA_TYPE = "kunai:write_config"

    def __init__(self):
        """Initializes event data."""
        super().__init__()
        self.path = None


class KunaiJSONLPlugin(interface.JSONLPlugin):
    """JSON-L parser plugin for Kunai log files.

    Kunai (https://github.com/kunai-project/kunai) is a Linux eBPF based
    security monitoring tool that writes one JSON event per line.
    """

    NAME = "kunai"
    DATA_FORMAT = "Kunai log file"

    # Maps the name of an attribute of the event data to the path of the value
    # in the JSON dictionary of the log record.
    _COMMON_ATTRIBUTES = {
        "ancestors": ("data", "ancestors"),
        "batch_identifier": ("info", "event", "batch"),
        "command_line": ("data", "command_line"),
        "container_name": ("info", "host", "container", "name"),
        "container_type": ("info", "host", "container", "type"),
        "detection_iocs": ("detection", "iocs"),
        "detection_rules": ("detection", "rules"),
        "detection_severity": ("detection", "severity"),
        "detection_tags": ("detection", "tags"),
        "detection_techniques": ("detection", "attack"),
        "event_identifier": ("info", "event", "id"),
        "event_name": ("info", "event", "name"),
        "event_uuid": ("info", "event", "uuid"),
        "executable": ("data", "exe", "path"),
        "filter_actions": ("filter", "actions"),
        "filter_rules": ("filter", "rules"),
        "filter_tags": ("filter", "tags"),
        "group_identifier": ("info", "task", "gid"),
        "group_name": ("info", "task", "group"),
        "host_identifier": ("info", "host", "uuid"),
        "hostname": ("info", "host", "name"),
        "mount_namespace": ("info", "task", "namespaces", "mnt"),
        "parent_group_identifier": ("info", "parent_task", "gid"),
        "parent_group_name": ("info", "parent_task", "group"),
        "parent_process_guuid": ("info", "parent_task", "guuid"),
        "parent_process_identifier": ("info", "parent_task", "pid"),
        "parent_process_name": ("info", "parent_task", "name"),
        "parent_thread_group_identifier": ("info", "parent_task", "tgid"),
        "parent_user_identifier": ("info", "parent_task", "uid"),
        "parent_username": ("info", "parent_task", "user"),
        "process_guuid": ("info", "task", "guuid"),
        "process_identifier": ("info", "task", "pid"),
        "process_name": ("info", "task", "name"),
        "thread_group_identifier": ("info", "task", "tgid"),
        "user_identifier": ("info", "task", "uid"),
        "username": ("info", "task", "user"),
    }

    _EXECVE_ATTRIBUTES = {
        "executable_size": ("data", "exe", "size"),
        "executable_hash_error": ("data", "exe", "error"),
        "executable_md5_hash": ("data", "exe", "md5"),
        "parent_command_line": ("data", "parent_command_line"),
        "parent_executable": ("data", "parent_exe"),
        "executable_sha1_hash": ("data", "exe", "sha1"),
        "executable_sha256_hash": ("data", "exe", "sha256"),
        "executable_sha512_hash": ("data", "exe", "sha512"),
    }

    _EXECVE_SCRIPT_ATTRIBUTES = {
        **_EXECVE_ATTRIBUTES,
        "interpreter_size": ("data", "interpreter", "size"),
        "interpreter_hash_error": ("data", "interpreter", "error"),
        "interpreter_md5_hash": ("data", "interpreter", "md5"),
        "interpreter_path": ("data", "interpreter", "path"),
        "interpreter_sha1_hash": ("data", "interpreter", "sha1"),
        "interpreter_sha256_hash": ("data", "interpreter", "sha256"),
        "interpreter_sha512_hash": ("data", "interpreter", "sha512"),
    }

    _NETWORK_FLOW_ATTRIBUTES = {
        "community_id": ("data", "community_id"),
        "destination_hostname": ("data", "dst", "hostname"),
        "destination_ip_address": ("data", "dst", "ip"),
        "destination_is_public": ("data", "dst", "public"),
        "destination_port": ("data", "dst", "port"),
        "protocol": ("data", "socket", "proto"),
        "socket_domain": ("data", "socket", "domain"),
        "socket_type": ("data", "socket", "type"),
        "source_ip_address": ("data", "src", "ip"),
        "source_port": ("data", "src", "port"),
    }

    _CONNECT_ATTRIBUTES = {
        **_NETWORK_FLOW_ATTRIBUTES,
        "connected": ("data", "connected"),
    }

    _SEND_DATA_ATTRIBUTES = {
        **_NETWORK_FLOW_ATTRIBUTES,
        "data_entropy": ("data", "data_entropy"),
        "data_size": ("data", "data_size"),
    }

    _BPF_PROGRAM_LOAD_ATTRIBUTES = {
        "bpf_program_attached_function": ("data", "attached_func"),
        "bpf_program_identifier": ("data", "id"),
        "bpf_program_kernel_symbol": ("data", "ksym"),
        "bpf_program_loaded": ("data", "loaded"),
        "bpf_program_md5_hash": ("data", "bpf_prog", "md5"),
        "bpf_program_name": ("data", "name"),
        "bpf_program_sha1_hash": ("data", "bpf_prog", "sha1"),
        "bpf_program_sha256_hash": ("data", "bpf_prog", "sha256"),
        "bpf_program_sha512_hash": ("data", "bpf_prog", "sha512"),
        "bpf_program_size": ("data", "bpf_prog", "size"),
        "bpf_program_tag": ("data", "tag"),
        "bpf_program_type_identifier": ("data", "prog_type", "id"),
        "bpf_program_type_name": ("data", "prog_type", "name"),
        "bpf_program_verified_instructions": ("data", "verified_insns"),
    }

    _BPF_SOCKET_FILTER_ATTRIBUTES = {
        "attached": ("data", "attached"),
        "bpf_filter_length": ("data", "filter", "len"),
        "bpf_filter_md5_hash": ("data", "filter", "md5"),
        "bpf_filter_sha1_hash": ("data", "filter", "sha1"),
        "bpf_filter_sha256_hash": ("data", "filter", "sha256"),
        "bpf_filter_sha512_hash": ("data", "filter", "sha512"),
        "bpf_filter_size": ("data", "filter", "size"),
        "protocol": ("data", "socket", "proto"),
        "socket_domain": ("data", "socket", "domain"),
        "socket_type": ("data", "socket", "type"),
    }

    _EXIT_GROUP_ATTRIBUTES = {
        "error_code": ("data", "error_code"),
    }

    # Attributes of the events that only have a path.
    _PATH_ATTRIBUTES = {
        "path": ("data", "path"),
    }

    _FILE_RENAME_ATTRIBUTES = {
        "new_path": ("data", "new"),
        "old_path": ("data", "old"),
    }

    _FILE_SCAN_ATTRIBUTES = {
        "file_hash_error": ("data", "meta", "error"),
        "file_md5_hash": ("data", "meta", "md5"),
        "file_sha1_hash": ("data", "meta", "sha1"),
        "file_sha256_hash": ("data", "meta", "sha256"),
        "file_sha512_hash": ("data", "meta", "sha512"),
        "file_size": ("data", "meta", "size"),
        "path": ("data", "path"),
        "positives": ("data", "positives"),
        "scan_error": ("data", "scan_error"),
        "signatures": ("data", "signatures"),
        "source_event_uuid": ("data", "source_event"),
    }

    _FILE_UNLINK_ATTRIBUTES = {
        "path": ("data", "path"),
        "success": ("data", "success"),
    }

    _KILL_ATTRIBUTES = {
        "signal": ("data", "signal"),
        "target_command_line": ("data", "target", "command_line"),
        "target_executable": ("data", "target", "exe", "path"),
        "target_group_identifier": ("data", "target", "task", "gid"),
        "target_group_name": ("data", "target", "task", "group"),
        "target_mount_namespace": ("data", "target", "task", "namespaces", "mnt"),
        "target_process_guuid": ("data", "target", "task", "guuid"),
        "target_process_identifier": ("data", "target", "task", "pid"),
        "target_process_name": ("data", "target", "task", "name"),
        "target_thread_group_identifier": ("data", "target", "task", "tgid"),
        "target_user_identifier": ("data", "target", "task", "uid"),
        "target_username": ("data", "target", "task", "user"),
    }

    _MMAP_EXEC_ATTRIBUTES = {
        "mapped_hash_error": ("data", "mapped", "error"),
        "mapped_md5_hash": ("data", "mapped", "md5"),
        "mapped_path": ("data", "mapped", "path"),
        "mapped_sha1_hash": ("data", "mapped", "sha1"),
        "mapped_sha256_hash": ("data", "mapped", "sha256"),
        "mapped_sha512_hash": ("data", "mapped", "sha512"),
        "mapped_size": ("data", "mapped", "size"),
    }

    _MPROTECT_EXEC_ATTRIBUTES = {
        "address": ("data", "addr"),
        "protection": ("data", "prot"),
    }

    _DNS_QUERY_ATTRIBUTES = {
        "community_id": ("data", "community_id"),
        "dns_server_ip_address": ("data", "dns_server", "ip"),
        "dns_server_is_public": ("data", "dns_server", "public"),
        "dns_server_port": ("data", "dns_server", "port"),
        "protocol": ("data", "socket", "proto"),
        "query": ("data", "query"),
        "response": ("data", "response"),
        "socket_domain": ("data", "socket", "domain"),
        "socket_type": ("data", "socket", "type"),
        "source_ip_address": ("data", "src", "ip"),
        "source_port": ("data", "src", "port"),
    }

    _INIT_MODULE_ATTRIBUTES = {
        "loaded": ("data", "loaded"),
        "module_arguments": ("data", "args"),
        "module_name": ("data", "module_name"),
        "syscall": ("data", "syscall"),
    }

    _START_ATTRIBUTES = {
        "kunai_config_sha256_hash": ("data", "kunai", "config", "sha256"),
        "kunai_executable": ("data", "kunai", "exe", "path"),
        "kunai_executable_hash_error": ("data", "kunai", "exe", "error"),
        "kunai_executable_md5_hash": ("data", "kunai", "exe", "md5"),
        "kunai_executable_sha1_hash": ("data", "kunai", "exe", "sha1"),
        "kunai_executable_sha256_hash": ("data", "kunai", "exe", "sha256"),
        "kunai_executable_sha512_hash": ("data", "kunai", "exe", "sha512"),
        "kunai_executable_size": ("data", "kunai", "exe", "size"),
        "kunai_version": ("data", "kunai", "version"),
        "system_domain_name": ("data", "system", "domainname"),
        "system_machine": ("data", "system", "machine"),
        "system_name": ("data", "system", "sysname"),
        "system_release": ("data", "system", "release"),
        "system_version": ("data", "system", "version"),
        "uptime": ("data", "system", "uptime"),
    }

    # Maps the name of a date and time attribute of the event data to the path of
    # the ISO 8601 string in the JSON dictionary of the log record. Attributes that
    # the event data class does not have are skipped.
    _DATE_TIME_ATTRIBUTES = {
        "boot_time": ("data", "system", "boot_time"),
        "recorded_time": ("info", "utc_time"),
    }

    # Maps the name of a Kunai event to the event data class and the attributes
    # that are specific to that event.
    _EVENT_DEFINITIONS = {
        "bpf_prog_load": (KunaiBPFProgramLoadEventData, _BPF_PROGRAM_LOAD_ATTRIBUTES),
        "bpf_socket_filter": (
            KunaiBPFSocketFilterEventData,
            _BPF_SOCKET_FILTER_ATTRIBUTES,
        ),
        "connect": (KunaiConnectEventData, _CONNECT_ATTRIBUTES),
        "dns_query": (KunaiDNSQueryEventData, _DNS_QUERY_ATTRIBUTES),
        "execve": (KunaiExecveEventData, _EXECVE_ATTRIBUTES),
        "execve_script": (KunaiExecveScriptEventData, _EXECVE_SCRIPT_ATTRIBUTES),
        "exit_group": (KunaiExitGroupEventData, _EXIT_GROUP_ATTRIBUTES),
        "file_create": (KunaiFileCreateEventData, _PATH_ATTRIBUTES),
        "file_rename": (KunaiFileRenameEventData, _FILE_RENAME_ATTRIBUTES),
        "file_scan": (KunaiFileScanEventData, _FILE_SCAN_ATTRIBUTES),
        "file_unlink": (KunaiFileUnlinkEventData, _FILE_UNLINK_ATTRIBUTES),
        "init_module": (KunaiInitModuleEventData, _INIT_MODULE_ATTRIBUTES),
        "kill": (KunaiKillEventData, _KILL_ATTRIBUTES),
        "mmap_exec": (KunaiMmapExecEventData, _MMAP_EXEC_ATTRIBUTES),
        "mprotect_exec": (KunaiMprotectExecEventData, _MPROTECT_EXEC_ATTRIBUTES),
        "read_config": (KunaiReadConfigEventData, _PATH_ATTRIBUTES),
        "send_data": (KunaiSendDataEventData, _SEND_DATA_ATTRIBUTES),
        "start": (KunaiStartEventData, _START_ATTRIBUTES),
        "write_close": (KunaiWriteCloseEventData, _PATH_ATTRIBUTES),
        "write_config": (KunaiWriteConfigEventData, _PATH_ATTRIBUTES),
    }

    def _GetValueByPath(self, json_dict, path):
        """Retrieves a value from nested JSON dictionaries.

        Args:
          json_dict (dict): JSON dictionary.
          path (tuple[str]): names of the nested values to retrieve.

        Returns:
          object: value or None if not set or empty.
        """
        value = json_dict
        for name in path:
            if not isinstance(value, dict):
                return None
            value = value.get(name)

        if value == "":
            return None
        return value

    def _ParseRecord(self, parser_mediator, json_dict):
        """Parses a Kunai log record.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary of the log record.
        """
        event_name = self._GetValueByPath(json_dict, ("info", "event", "name"))

        event_data_class, attributes = KunaiEventData, {}
        if isinstance(event_name, str):
            event_data_class, attributes = self._EVENT_DEFINITIONS.get(
                event_name, (event_data_class, attributes)
            )

        event_data = event_data_class()

        # Events without a dedicated event data class keep their specific data, so
        # that they are not silently dropped.
        if event_data_class is KunaiEventData:
            data = json_dict.get("data")
            if data is not None:
                event_data.data = json.dumps(
                    data, sort_keys=True, separators=(",", ":")
                )

        for attribute_paths in (self._COMMON_ATTRIBUTES, attributes):
            for attribute_name, path in attribute_paths.items():
                value = self._GetValueByPath(json_dict, path)
                setattr(event_data, attribute_name, value)

        corrupted = False

        for attribute_name, path in self._DATE_TIME_ATTRIBUTES.items():
            time_string = self._GetValueByPath(json_dict, path)
            if time_string is None or not hasattr(event_data, attribute_name):
                continue

            if not isinstance(time_string, str):
                parser_mediator.ProduceWarning(
                    f"Unable to parse ISO8601 string: {time_string!s} with error: "
                    f"unsupported value type"
                )
                corrupted = True
                continue

            try:
                date_time = dfdatetime_time_elements.TimeElementsInNanoseconds()
                date_time.CopyFromStringISO8601(time_string)
                setattr(event_data, attribute_name, date_time)
            except ValueError as exception:
                parser_mediator.ProduceWarning(
                    f"Unable to parse ISO8601 string: {time_string!s} with error: "
                    f"{exception!s}"
                )
                corrupted = True

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def CheckRequiredFormat(self, json_dict):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          json_dict (dict): JSON dictionary of the log record.

        Returns:
          bool: True if this is the correct parser, False otherwise.
        """
        if self._GetValueByPath(json_dict, ("info", "event", "source")) != "kunai":
            return False

        if not isinstance(json_dict.get("data"), dict):
            return False

        utc_time = self._GetValueByPath(json_dict, ("info", "utc_time"))
        return isinstance(utc_time, str)


jsonl_parser.JSONLParser.RegisterPlugin(KunaiJSONLPlugin)
