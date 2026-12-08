package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

type change struct {
	target    string
	backup    string
	discard   string
	installed bool
}

type swap struct {
	changes []change
}

func (work *swap) replace(target, candidate, backup string) error {
	entry := change{target: target, discard: backup + ".discard"}
	if _, err := os.Lstat(target); err == nil {
		if err := os.Rename(target, backup); err != nil {
			return err
		}
		entry.backup = backup
	} else if !os.IsNotExist(err) {
		return err
	}
	work.changes = append(work.changes, entry)
	if err := os.Rename(candidate, target); err != nil {
		return err
	}
	work.changes[len(work.changes)-1].installed = true
	return nil
}

func (work *swap) rollback() error {
	var failures []error
	for i := len(work.changes) - 1; i >= 0; i-- {
		entry := work.changes[i]
		if entry.installed {
			// Move the new data aside so rollback can be retried if the old
			// file cannot immediately be restored.
			if err := os.Rename(entry.target, entry.discard); err != nil {
				failures = append(failures, err)
				continue
			}
			work.changes[i].installed = false
		}
		if entry.backup != "" {
			if err := os.Rename(entry.backup, entry.target); err != nil {
				failures = append(failures, err)
				continue
			}
			work.changes[i].backup = ""
		}
		os.RemoveAll(entry.discard)
	}
	return errors.Join(failures...)
}

func (work *swap) install(app, candidate installation, backup string) error {
	if err := os.Mkdir(backup, 0700); err != nil {
		return err
	}
	if app.platform == "darwin-arm64" {
		return work.replace(app.path, candidate.path, filepath.Join(backup, "VoxDrop.app"))
	}

	entries, err := os.ReadDir(candidate.path)
	if err != nil {
		return err
	}
	names := make([]string, 0, len(entries))
	for _, entry := range entries {
		if !windowsEntries[entry.Name()] {
			return errors.New("Unbekannter Programmdateiname")
		}
		if entry.Name() != "VoxDrop.exe" {
			names = append(names, entry.Name())
		}
	}
	sort.Strings(names)
	// Replace the Start menu and desktop target after the other files.
	for _, name := range append(names, "VoxDrop.exe") {
		if err := work.replace(filepath.Join(app.path, name), filepath.Join(candidate.path, name), filepath.Join(backup, name)); err != nil {
			return err
		}
	}
	return nil
}

func writeJSON(file string, contents any) error {
	data, err := json.Marshal(contents)
	if err != nil {
		return err
	}
	temporary := file + ".tmp"
	if err := os.WriteFile(temporary, data, 0600); err != nil {
		return err
	}
	return os.Rename(temporary, file)
}

func activeVersion(stage, version string) error {
	return writeJSON(filepath.Join(stage, "launch.json"), map[string]string{"version": version})
}

func launch(app installation, profile string) error {
	if app.platform == "darwin-arm64" {
		args := []string{"-n", "--env", "VOXDROP_PROFILE=" + profile}
		if modelDir := os.Getenv("VOXDROP_MODEL_DATA"); modelDir != "" {
			args = append(args, "--env", "VOXDROP_MODEL_DATA="+modelDir)
		}
		return exec.Command("/usr/bin/open", append(args, "-a", app.path)...).Run()
	}
	process := exec.Command(filepath.Join(app.path, "VoxDrop.exe"))
	process.Env = append(os.Environ(), "VOXDROP_PROFILE="+profile)
	if err := process.Start(); err != nil {
		return err
	}
	return process.Process.Release()
}

func awaitReady(stage, version string, timeout time.Duration) bool {
	deadline := time.Now().Add(timeout)
	for {
		data, err := os.ReadFile(filepath.Join(stage, "ready"))
		if err == nil && string(data) == version {
			return true
		}
		if time.Now().After(deadline) {
			return false
		}
		time.Sleep(300 * time.Millisecond)
	}
}

func apply(app installation, stage, profile, parent string) (failure error) {
	stage, err := filepath.EvalSymlinks(stage)
	if err != nil || filepath.Dir(stage) != app.workDir() || !strings.HasPrefix(filepath.Base(stage), stagePrefix) {
		return errors.New("Ungültiger lokaler Update-Ordner")
	}
	pid, err := strconv.Atoi(parent)
	if err != nil || pid <= 1 {
		return errors.New("Ungültiger VoxDrop-Prozess")
	}
	oldVersion, err := app.version()
	if err != nil {
		return err
	}
	lockPath := filepath.Join(app.workDir(), ".voxdrop-update.lock")
	lock, err := os.OpenFile(lockPath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return fmt.Errorf("Ein anderes Update hat den Programmordner reserviert: %w", err)
	}
	fmt.Fprintln(lock, stage)
	lock.Close()
	defer os.Remove(lockPath)
	if err := waitUntilClosed(pid, 30*time.Second); err != nil {
		return err
	}

	backup := filepath.Join(stage, "previous")
	work := swap{}
	resultPath := filepath.Join(profile, "updates", "result.json")
	report := map[string]string{}
	defer func() {
		if failure != nil {
			report["error"] = failure.Error()
			if rollbackErr := work.rollback(); rollbackErr != nil {
				report["error"] += ". Die bisherige Version liegt im Sicherungsordner " + backup
				report["recovery"] = backup
				failure = errors.Join(failure, rollbackErr)
				_ = writeJSON(resultPath, report)
				return
			}
			_ = activeVersion(stage, oldVersion)
		} else {
			report["version"], _ = app.version()
		}
		os.RemoveAll(backup)
		_ = writeJSON(resultPath, report)
		if failure != nil {
			_ = launch(app, profile)
		}
		os.RemoveAll(filepath.Join(stage, "payload"))
		os.Remove(filepath.Join(stage, "package.zip"))
	}()

	candidate, err := stageBundle(app, stage)
	if err != nil {
		return err
	}
	version, err := candidate.version()
	if err != nil {
		return err
	}
	if err := work.install(app, candidate, backup); err != nil {
		return err
	}
	if err := activeVersion(stage, version); err != nil {
		return err
	}
	// LaunchServices may wait for a Gatekeeper approval even if 'open'
	// returns an error. Allow the application to report readiness itself.
	if err := launch(app, profile); err != nil && app.platform != "darwin-arm64" {
		return err
	}
	if !awaitReady(stage, version, 5*time.Minute) {
		_ = os.WriteFile(filepath.Join(stage, "abort"), []byte(version), 0600)
		if !awaitReady(stage, version, 5*time.Second) {
			return errors.New("Die aktualisierte App hat ihren Start nicht bestätigt. Die vorige Version wird wiederhergestellt")
		}
	}
	return nil
}
