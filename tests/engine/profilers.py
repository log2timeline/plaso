#!/usr/bin/env python3
"""Tests for the profiler classes."""

import gzip
import os
import time
import unittest


from plaso.containers import tasks
from plaso.engine import configurations
from plaso.engine import processing_status
from plaso.engine import profilers

from tests import test_lib as shared_test_lib


class CPUTimeMeasurementTest(shared_test_lib.BaseTestCase):
    """Tests for the CPU time measurement."""

    def testSampleStartStop(self):
        """Tests the SampleStart and SampleStop functions."""
        cpu_measurement = profilers.CPUTimeMeasurement()
        cpu_measurement.SampleStart()
        cpu_measurement.SampleStop()


class SampleFileProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the shared functionality for sample file-based profilers."""

    # pylint: disable=protected-access

    def testStartStop(self):
        """Tests the Start and Stop functions."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.SampleFileProfiler(
                "test", profiling_configuration
            )

            setattr(test_profiler, "_FILENAME_PREFIX", "test")
            setattr(test_profiler, "_FILE_HEADER", "test")

            test_profiler.Start()

            test_profiler.Stop()


class CachesProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the caches profiler."""

    def testSample(self):
        """Tests the SampleHit and SampleMiss functions."""
        profiling_configuration = configurations.ProfilingConfiguration()
        profiling_configuration.sample_rate = 2

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.CachesProfiler("test", profiling_configuration)

            # Test that lookups are ignored when the profiler is not started.
            test_profiler.SampleHit("test_cache")

            test_profiler.Start()

            test_profiler.SampleMiss("test_cache")
            test_profiler.SampleHit("test_cache")
            test_profiler.SampleHit("test_cache")
            test_profiler.SampleMiss("other_cache")

            test_profiler.Stop()

            test_profiler.SampleHit("test_cache")

            sample_file_path = os.path.join(temp_directory, "caches-test.csv.gz")
            with gzip.open(sample_file_path, "rt", encoding="utf-8") as file_object:
                lines = file_object.read().splitlines()

        self.assertEqual(lines[0], "Time\tName\tHits\tMisses")

        samples = [line.split("\t")[1:] for line in lines[1:]]
        self.assertEqual(
            samples,
            [
                ["test_cache", "1", "1"],
                ["other_cache", "0", "1"],
                ["test_cache", "2", "1"],
            ],
        )

    def testStop(self):
        """Tests the Stop function."""
        profiling_configuration = configurations.ProfilingConfiguration()

        # Test that the last sample is not written twice.
        for sample_rate, expected_samples in (
            (0, [["test_cache", "3", "1"]]),
            (2, [["test_cache", "1", "1"], ["test_cache", "3", "1"]]),
            (3, [["test_cache", "2", "1"], ["test_cache", "3", "1"]]),
            (4, [["test_cache", "3", "1"]]),
        ):
            profiling_configuration.sample_rate = sample_rate

            with shared_test_lib.TempDirectory() as temp_directory:
                profiling_configuration.directory = temp_directory

                test_profiler = profilers.CachesProfiler(
                    "test", profiling_configuration
                )
                test_profiler.Start()

                test_profiler.SampleMiss("test_cache")
                for _ in range(3):
                    test_profiler.SampleHit("test_cache")

                test_profiler.Stop()

                sample_file_path = os.path.join(temp_directory, "caches-test.csv.gz")
                with gzip.open(sample_file_path, "rt", encoding="utf-8") as file_object:
                    lines = file_object.read().splitlines()

            samples = [line.split("\t")[1:] for line in lines[1:]]
            self.assertEqual(samples, expected_samples)


class CPUTimeProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the CPU time profiler."""

    def testStartStopTiming(self):
        """Tests the StartTiming and StopTiming functions."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.CPUTimeProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                test_profiler.StartTiming("test_profile")
                time.sleep(0.01)
                test_profiler.StopTiming("test_profile")

            test_profiler.Stop()


class MemoryProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the memory profiler."""

    def testSample(self):
        """Tests the Sample function."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.MemoryProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                test_profiler.Sample("main", 400)
                time.sleep(0.01)

            test_profiler.Stop()


class AnalyzersProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the analyzers CPU time profiler."""

    def testStartStopTiming(self):
        """Tests the StartTiming and StopTiming functions."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.AnalyzersProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                test_profiler.StartTiming("test_profile")
                time.sleep(0.01)
                test_profiler.StopTiming("test_profile")

            test_profiler.Stop()


class ProcessingProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the processing CPU time profiler."""

    def testStartStopTiming(self):
        """Tests the StartTiming and StopTiming functions."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.ProcessingProfiler(
                "test", profiling_configuration
            )

            test_profiler.Start()

            for _ in range(5):
                test_profiler.StartTiming("test_profile")
                time.sleep(0.01)
                test_profiler.StopTiming("test_profile")

            test_profiler.Stop()


class SerializersProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the serializers CPU time profiler."""

    def testStartStopTiming(self):
        """Tests the StartTiming and StopTiming functions."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.SerializersProfiler(
                "test", profiling_configuration
            )

            test_profiler.Start()

            for _ in range(5):
                test_profiler.StartTiming("test_profile")
                time.sleep(0.01)
                test_profiler.StopTiming("test_profile")

            test_profiler.Stop()


class StorageProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the storage profiler."""

    def testSample(self):
        """Tests the Sample function."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.StorageProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                test_profiler.StartTiming("test_profile")
                time.sleep(0.01)
                test_profiler.StopTiming("test_profile")
                test_profiler.Sample("test_profile", "read", "test", 1024, 128)

            test_profiler.Stop()


class TaskQueueProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the task queue profiler."""

    def testSample(self):
        """Tests the Sample function."""
        task_status = processing_status.TasksStatus()

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.TaskQueueProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                test_profiler.Sample(task_status)
                time.sleep(0.01)

            test_profiler.Stop()


class TasksProfilerTest(shared_test_lib.BaseTestCase):
    """Tests for the tasks profiler."""

    def testSample(self):
        """Tests the Sample function."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.TasksProfiler("test", profiling_configuration)

            test_profiler.Start()

            for _ in range(5):
                task = tasks.Task()
                test_profiler.Sample(task, "queued")
                time.sleep(0.01)

            test_profiler.Stop()


if __name__ == "__main__":
    unittest.main()
