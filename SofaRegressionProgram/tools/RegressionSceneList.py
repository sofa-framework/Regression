from enum import Enum
import os
import math
import tools.RegressionSceneData as RegressionSceneData
import tools.RegressionHelper as helper
import tools.RegressionUtils as RegressionUtils # CI-UPDATE-REF
import tools.RegressionWorker as RegressionWorker
import sys
from pathlib import Path

import re

## This class is responsible for loading a file.regression-tests to gather the list of scene to test with all arguments
## It will provide the API to launch the tests or write refs on all scenes contained in this file
class RegressionSceneList:

    class RegressionType(Enum):
        STATE = (RegressionUtils.STATE_PREFIX, RegressionSceneData.StateRegressionSceneData)
        TOPOLOGY = (RegressionUtils.TOPOLOGY_PREFIX, RegressionSceneData.TopologyRegressionSceneData)


    def __init__(self, file_path, filter, disable_progress_bar = False, verbose = 1, nbr_jobs = 1, write_mode = False):
        """
        /// Path to the file.regression-tests containing the list of scene to tests with all arguments
        std::string filePath;
        """
        self.file_path = file_path

        self.regression_type = None
        for reg_type in RegressionSceneList.RegressionType:
           if reg_type.value[0] in Path(self.file_path).name:
               self.regression_type = reg_type
               break

        if self.regression_type is None:
            raise ValueError(f"Regression type {Path(self.file_path).name} not recognize, can be of types {[reg_type.value[0] for reg_type in RegressionSceneList.RegressionType]}.")

        self.filter = filter
        self.file_dir = os.path.dirname(file_path)
        self.scenes_data_sets = [] # List<RegressionSceneData>
        self.nbr_errors = 0
        self.nbr_crash = 0
        self.nbr_parsing_errors = 0 # number of lines of the list file that could not be used
        self.ref_dir_path = None
        self.disable_progress_bar = disable_progress_bar
        self.verbose = verbose
        self.legacy_mode = False
        self.nbr_jobs = nbr_jobs # number of scenes simulated at the same time
        self.curr_os = helper.get_os()
        self.failed_scenes = [] # CI-UPDATE-REF: scene paths that failed or crashed
        self.write_mode = write_mode # CI-UPDATE-REF: references are generated, a missing reference directory is created


    ################
    # GETERS
    ################
    def get_nbr_scenes(self):
        return len(self.scenes_data_sets)

    def get_nbr_errors(self):
        return self.nbr_errors

    def get_nbr_crash(self):
        return self.nbr_crash

    def get_nbr_parsing_errors(self):
        return self.nbr_parsing_errors

    def log_scenes_errors(self):
        for scene in self.scenes_data_sets:
            scene.log_errors()

    def set_legacy_mode(self, legacy_mode):
        self.legacy_mode = legacy_mode


    def parsing_error(self, line_number, message, err_log_stream = None):
        """Report a line of the list file that cannot be used, and count it.

        A malformed line only invalidates the scene it describes: it must never
        interrupt the parsing of the file, nor the whole regression run.
        """
        self.nbr_parsing_errors = self.nbr_parsing_errors + 1
        helper.writeError(f"{self.file_path}:{line_number}: {message}", self.verbose, err_log_stream = err_log_stream)

    def parsing_warning(self, line_number, message):
        helper.writeWarning(f"{self.file_path}:{line_number}: {message}", self.verbose)


    def parse_scene_line(self, values, line_number, err_log_stream = None):
        """Parse one scene line of the list file.

        Args:
            values (list): the whitespace separated fields of the line.
            line_number (int): line number in the list file, for error reporting.

        Returns:
            RegressionSceneData: the described scene, or None if the line is
            invalid. In that case the error has already been reported.
        """
        expected_fields = "<scene path> <steps> <epsilon> <meca_in_mapping> <dump_number_step>"
        if len(values) > 5:
            self.parsing_warning(line_number, f"expecting at most 5 fields "
                                f"({expected_fields}), got {len(values)}. Extra fields are ignored.")

        steps = 1000
        epsilon = 0.0001
        meca_in_mapping = False
        dump_number_step = 1

        if len(values) < 2:
            self.parsing_warning(line_number, f"cannot evaluate steps. "
                                f"Default value {steps} will be used instead.")
        else:
            try:
                steps = int(values[1])
            except ValueError:
                self.parsing_error(line_number, f"steps must be an integer, got '{values[1]}'. "
                                                f"Expecting: {expected_fields}. Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None
            if steps <= 0:
                self.parsing_error(line_number, f"steps must be strictly positive, got {steps}. "
                                                f"Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None

        if len(values) < 3:
            self.parsing_warning(line_number, f"cannot evaluate epsilon. "
                                f"Default value {epsilon} will be used instead.")
        else:
            try:
                epsilon = float(values[2])
            except ValueError:
                self.parsing_error(line_number, f"epsilon must be a number, got '{values[2]}'. "
                                                f"Expecting: {expected_fields}. Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None

            if not math.isfinite(epsilon) or epsilon < 0:
                self.parsing_error(line_number, f"epsilon must be a finite positive number, got {epsilon}. "
                                                f"Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None

        if len(values) < 4:
            self.parsing_warning(line_number, f"cannot evaluate meca_in_mapping. "
                                f"Default value {meca_in_mapping} will be used instead.")
        elif values[3] not in ('0', '1'):
            self.parsing_error(line_number, f"meca_in_mapping must be 0 or 1, got '{values[3]}'. "
                                            f"Expecting: {expected_fields}. Skipping this scene.",
                                            err_log_stream = err_log_stream)
            return None
        else:
            meca_in_mapping = (values[3] == '1')  # converting string to Bool always gives True

        if len(values) < 5:
            self.parsing_warning(line_number, f"cannot evaluate dump_number_step. "
                                f"Default value {dump_number_step} will be used instead.")
        else:
            try:
                dump_number_step = int(values[4])
            except ValueError:
                self.parsing_error(line_number, f"dump_number_step must be an integer, got '{values[4]}'. "
                                                f"Expecting: {expected_fields}. Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None
            # dump_number_step is used as a divider of the number of steps
            if dump_number_step <= 0:
                self.parsing_error(line_number, f"dump_number_step must be strictly positive, "
                                                f"got {dump_number_step}. Skipping this scene.",
                                                err_log_stream = err_log_stream)
                return None

        full_file_path = os.path.normpath(os.path.join(self.file_dir, values[0]))
        if not os.path.isfile(full_file_path):
            self.parsing_error(line_number, f"scene file does not exist: {full_file_path}. "
                                            f"Skipping this scene.",
                                            err_log_stream = err_log_stream)
            return None

        full_ref_file_path = RegressionUtils.reference_file_path(self.ref_dir_path, self.curr_os, values[0]) # CI-UPDATE-REF

        return self.regression_type.value[1](full_file_path, full_ref_file_path,
                                                       steps, epsilon, meca_in_mapping, dump_number_step,
                                                       self.disable_progress_bar, self.verbose)


    def process_file(self, err_log_stream = None):
        with open(self.file_path, 'r') as the_file:
            data = the_file.readlines()
        the_file.close()

        count = 0
        for idx, line in enumerate(data):
            line_number = idx + 1

            if line.startswith("#"):
                continue

            values = line.split()
            if len(values) == 0:
                continue

            if count == 0:
# >>> CI-UPDATE-REF BEGIN
                self.ref_dir_path = RegressionUtils.resolve_reference_dir(self.file_path, values[0])
                if self.ref_dir_path is None:
                    self.parsing_error(line_number, f"the environment variable $REGRESSION_DIR is required but not set. "
                                                    f"Please set this variable to the root directory of your regression tests to proceed. "
                                                    f"No scene of this file will be processed.",
                                                    err_log_stream = err_log_stream)
                    return
# <<< CI-UPDATE-REF END

                if not os.path.isdir(self.ref_dir_path):
# >>> CI-UPDATE-REF BEGIN
                    # When generating references, a missing directory only means that no
                    # reference has been written yet for this file: create it.
                    if self.write_mode:
                        try:
                            os.makedirs(self.ref_dir_path, exist_ok=True)
                        except OSError as e:
                            self.parsing_error(line_number, f"reference directory does not exist and cannot be created: "
                                                            f"{self.ref_dir_path} ({e}). "
                                                            f"No scene of this file will be processed.",
                                                            err_log_stream = err_log_stream)
                            return
                        helper.writeLog(f'Reference directory created: {self.ref_dir_path}', self.verbose)
                    else:
# <<< CI-UPDATE-REF END
                        self.parsing_error(line_number, f"reference directory does not exist: {self.ref_dir_path}. "
                                                        f"No scene of this file will be processed.",
                                                        err_log_stream = err_log_stream)
                        return

                helper.writeLog(f'Reference directory mentioned by file \'{self.file_path}\': {self.ref_dir_path}', self.verbose)
                count = count + 1
                continue

            if self.filter is not None and re.search(self.filter, values[0]) is None:
                helper.writeLog(f'Filtered out {self.filter}: {values[0]}', self.verbose)
                continue

            # An invalid line is reported and skipped: the other scenes of the
            # file must still be processed.
            scene_data = self.parse_scene_line(values, line_number,
                                               err_log_stream = err_log_stream)
            if scene_data is None:
                continue

            #scene_data.printInfo()
            self.scenes_data_sets.append(scene_data)


    def build_task(self, id_scene, mode):
        """Return the task descriptor handed over to RegressionWorker for one scene.

        Each scene is run in its own process to guarantee a clean SOFA state
        (SOFA does not fully reset its global state between load/unload), which
        also makes it safe to run several of them at the same time.
        """
        return {
            "scene_list": self,
            "id_scene": id_scene,
            "scene_data": self.scenes_data_sets[id_scene],
            "mode": mode,
            "legacy": self.legacy_mode,
            "verbose": self.verbose,
        }


    def build_tasks(self, mode):
        """Return the task descriptors of every scene of this list."""
        return [self.build_task(i, mode) for i in range(len(self.scenes_data_sets))]


    def apply_result(self, task, result, log_prefix='', err_log_stream = None):
        """Collect the outcome reported by a worker process for one scene."""
        scene = self.scenes_data_sets[task["id_scene"]]

        if task["mode"] == "write":
            if not result.get("ok", False):
                helper.writeError(f"While writing references for {scene.file_scene_path}: {result.get('error')}", self.verbose, log_prefix, err_log_stream)
                self.nbr_crash += 1
                self.failed_scenes.append(scene.file_scene_path) # CI-UPDATE-REF
            else:
                helper.writeSuccess(f"Reference {scene.file_ref_path} written successfully !", self.verbose, log_prefix)
            return

        if not result.get("ok", False):
            # Hard failure (scene could not be loaded / worker crashed).
            self.nbr_crash += 1
            self.failed_scenes.append(scene.file_scene_path) # CI-UPDATE-REF
            helper.writeError(f"While trying to compare {scene.file_scene_path}: {result.get('error')}", self.verbose, log_prefix, err_log_stream)
            return

        # Bring the worker's outcome back so log_errors() reports it as usual.
        scene.apply_worker_result(result)
        scene.log_errors(log_prefix,err_log_stream)
        if not result.get("result", False):
            self.nbr_errors = self.nbr_errors + 1
            self.failed_scenes.append(scene.file_scene_path) # CI-UPDATE-REF


    def _run_tasks(self, mode, description):
        tasks = self.build_tasks(mode)
        return RegressionWorker.run_scene_tasks(
            tasks,
            nbr_jobs=self.nbr_jobs,
            on_result=self.apply_result,
            description=description,
            disable_progress_bar=self.disable_progress_bar)


    def write_references(self, id_scene, print_log = False):
        scene = self.scenes_data_sets[id_scene]
        helper.writeLog(f'Writing reference files for {scene.file_scene_path}.', self.verbose)

        task = self.build_task(id_scene, "write")
        result = RegressionWorker.run_scene_in_subprocess(
            scene, mode="write",
            disable_progress_bar=self.disable_progress_bar, verbose=self.verbose)
        self.apply_result(task, result)


    def write_all_references(self):
        return self._run_tasks("write", "Write all scenes from: " + self.file_path)


    def compare_references(self, id_scene):
        scene = self.scenes_data_sets[id_scene]
        if self.verbose:
            scene.print_info()

        task = self.build_task(id_scene, "compare")
        result = RegressionWorker.run_scene_in_subprocess(
            scene, mode="compare", legacy=self.legacy_mode,
            disable_progress_bar=self.disable_progress_bar, verbose=self.verbose)
        self.apply_result(task, result)


    def compare_all_references(self):
        return self._run_tasks("compare", "Compare all scenes from: " + self.file_path)

    def is_replay_available(self):
        if self.regression_type is not None:
            return self.regression_type.value[1].is_replay_available()
        return False

    def replay_references(self, id_scene):
        if (id_scene < 0 or id_scene >= len(self.scenes_data_sets)):
            helper.writeError(f'Id of the scene given for replay: {id_scene} is out of range [0, {len(self.scenes_data_sets) - 1}] from input regression list file.', self.verbose)
            return

        self.scenes_data_sets[id_scene].load_scene()
        self.scenes_data_sets[id_scene].add_compare_state()
        self.scenes_data_sets[id_scene].replay_references()
