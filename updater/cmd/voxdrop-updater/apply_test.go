package main

import (
	"archive/zip"
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func putFile(t *testing.T, root, name, data string) {
	t.Helper()
	p := filepath.Join(root, name)
	if err := os.MkdirAll(filepath.Dir(p), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
}

func expectFile(t *testing.T, root, name, expected string) {
	t.Helper()
	value, err := os.ReadFile(filepath.Join(root, name))
	if err != nil || string(value) != expected {
		t.Fatalf("%s: got %q, err %v, want %q", name, value, err, expected)
	}
}

func TestWindowsUpdateAndRollbackRetainRuntimeAndModels(t *testing.T) {
	root := t.TempDir()
	app := installation{filepath.Join(root, "current"), "windows-amd64"}
	candidate := installation{filepath.Join(root, "candidate"), "windows-amd64"}
	putFile(t, app.path, "Desktop/version.txt", "1.8.0")
	putFile(t, app.path, "VoxDrop.exe", "old executable")
	putFile(t, app.path, "Laufzeit/python/keep.txt", "runtime")
	putFile(t, app.path, "Modelle/keep.txt", "weights")
	putFile(t, candidate.path, "Desktop/version.txt", "1.8.1")
	putFile(t, candidate.path, "Engine/new.py", "# engine")
	putFile(t, candidate.path, "VoxDrop.exe", "new executable")
	work := swap{}
	if err := work.install(app, candidate, filepath.Join(root, "backup")); err != nil {
		t.Fatal(err)
	}
	expectFile(t, app.path, "Desktop/version.txt", "1.8.1")
	expectFile(t, app.path, "VoxDrop.exe", "new executable")
	expectFile(t, app.path, "Laufzeit/python/keep.txt", "runtime")
	expectFile(t, app.path, "Modelle/keep.txt", "weights")
	if err := work.rollback(); err != nil {
		t.Fatal(err)
	}
	expectFile(t, app.path, "Desktop/version.txt", "1.8.0")
	expectFile(t, app.path, "VoxDrop.exe", "old executable")
	expectFile(t, app.path, "Modelle/keep.txt", "weights")
	if _, err := os.Stat(filepath.Join(app.path, "Engine")); !os.IsNotExist(err) {
		t.Fatalf("new directory remained after rollback: %v", err)
	}
}

func TestWindowsPackageCannotTouchModelsOrWriteOutsideStage(t *testing.T) {
	for _, name := range []string{"VoxDrop/Modelle/file", "VoxDrop/Desktop/../../outside", "VoxDrop/Desktop/drive:c", "VoxDrop/Laufzeit/file"} {
		t.Run(name, func(t *testing.T) {
			root := t.TempDir()
			filename := filepath.Join(root, "suspect.zip")
			file, err := os.Create(filename)
			if err != nil {
				t.Fatal(err)
			}
			bundle := zip.NewWriter(file)
			entry, err := bundle.Create(name)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := entry.Write([]byte("contents")); err != nil {
				t.Fatal(err)
			}
			if err := bundle.Close(); err != nil {
				t.Fatal(err)
			}
			file.Close()
			if err := unzipWindows(filename, filepath.Join(root, "target")); err == nil {
				t.Fatal("unexpected archive entry was accepted")
			}
		})
	}
}

func TestLiveOwnerPreventsReplacement(t *testing.T) {
	if runtime.GOOS != "windows" && runtime.GOOS != "darwin" {
		t.Skip("supported platforms")
	}
	if err := waitUntilClosed(os.Getpid(), 50*time.Millisecond); err == nil {
		t.Fatal("live app was treated as closed")
	}
}
