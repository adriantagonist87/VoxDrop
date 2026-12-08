package main

import (
	"archive/zip"
	"crypto/ed25519"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"voxdrop/updater/internal/feed"
)

const publicKeyHex = "ffa18922700f41a234ee9767680489d1c49c49cf2b2cc7a2dd8e701298c25f64"
const stagePrefix = ".voxdrop-update-"

// The update server can redirect to GitHub's dedicated release storage.
func githubDownload(address string, timeout time.Duration) (io.ReadCloser, error) {
	client := http.Client{Timeout: timeout, CheckRedirect: func(request *http.Request, via []*http.Request) error {
		switch request.URL.Host {
		case "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com":
			if request.URL.Scheme == "https" && len(via) < 8 {
				return nil
			}
		}
		return errors.New("Der Update-Server hat an eine unbekannte Adresse weitergeleitet")
	}}
	response, err := client.Get(address)
	if err != nil {
		return nil, err
	}
	if response.StatusCode != http.StatusOK {
		response.Body.Close()
		return nil, fmt.Errorf("GitHub hat das Update mit HTTP %d beantwortet", response.StatusCode)
	}
	return response.Body, nil
}

func trustedRelease(data []byte) (feed.Release, error) {
	publicKey, err := hex.DecodeString(publicKeyHex)
	if err != nil {
		return feed.Release{}, err
	}
	return feed.Verify(data, ed25519.PublicKey(publicKey))
}

func fetchRelease() ([]byte, feed.Release, error) {
	body, err := githubDownload(feed.Releases+"latest/download/"+feed.Asset, 25*time.Second)
	if err != nil {
		return nil, feed.Release{}, err
	}
	defer body.Close()
	data, err := io.ReadAll(io.LimitReader(body, feed.MaxFeed+1))
	if err != nil {
		return nil, feed.Release{}, err
	}
	release, err := trustedRelease(data)
	return data, release, err
}

type installation struct {
	path     string
	platform string
}

func (app installation) workDir() string {
	if app.platform == "darwin-arm64" {
		return filepath.Dir(app.path)
	}
	return app.path
}

func (app installation) version() (string, error) {
	directory := app.path
	if app.platform == "darwin-arm64" {
		directory = filepath.Join(directory, "Contents", "Resources")
	}
	raw, err := os.ReadFile(filepath.Join(directory, "Desktop", "version.txt"))
	if err != nil {
		return "", err
	}
	value := strings.TrimSpace(string(raw))
	_, err = feed.Version(value)
	return value, err
}

func installedApp(value string) (installation, error) {
	resolved, err := filepath.EvalSymlinks(value)
	if err != nil {
		return installation{}, err
	}
	resolved, err = filepath.Abs(resolved)
	app := installation{resolved, runtime.GOOS + "-" + runtime.GOARCH}
	if err != nil {
		return app, err
	}
	if app.platform == "darwin-arm64" && filepath.Base(app.path) != "VoxDrop.app" {
		return app, errors.New("VoxDrop.app konnte am Installationspfad nicht gefunden werden")
	}
	if app.platform == "windows-amd64" {
		if info, err := os.Stat(filepath.Join(app.path, "VoxDrop.exe")); err != nil || !info.Mode().IsRegular() {
			return app, errors.New("VoxDrop.exe konnte am Installationspfad nicht gefunden werden")
		}
	}
	_, err = app.version()
	return app, err
}

func offer(app installation) error {
	_, release, err := fetchRelease()
	if err != nil {
		return err
	}
	current, err := app.version()
	if err != nil {
		return err
	}
	newer, err := feed.Newer(release.Version, current)
	if err != nil {
		return err
	}
	entry, available := release.Packages[app.platform]
	if available && newer {
		return json.NewEncoder(os.Stdout).Encode(map[string]any{"version": release.Version, "size": entry.Size})
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]any{})
}

func prepare(app installation, expected string) (directory string, err error) {
	data, release, err := fetchRelease()
	if err != nil {
		return "", err
	}
	current, err := app.version()
	if err != nil {
		return "", err
	}
	newer, err := feed.Newer(release.Version, current)
	entry, available := release.Packages[app.platform]
	if err != nil || !available || !newer || release.Version != expected {
		return "", errors.New("Das angebotene Update hat sich geändert. Bitte erneut nach Updates suchen")
	}

	stage, err := os.MkdirTemp(app.workDir(), stagePrefix)
	if err != nil {
		return "", fmt.Errorf("Der VoxDrop-Programmordner ist für das Update nicht beschreibbar: %w", err)
	}
	defer func() {
		if err != nil {
			os.RemoveAll(stage)
		}
	}()

	address, err := feed.PackageURL(release.Version, app.platform)
	if err != nil {
		return "", err
	}
	body, err := githubDownload(address, 45*time.Minute)
	if err != nil {
		return "", err
	}
	defer body.Close()
	archive, err := os.OpenFile(filepath.Join(stage, "package.zip"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return "", err
	}
	verifyErr := feed.VerifyPackage(body, archive, entry)
	closeErr := archive.Close()
	if err := errors.Join(verifyErr, closeErr); err != nil {
		return "", err
	}
	if err = os.WriteFile(filepath.Join(stage, feed.Asset), data, 0600); err != nil {
		return "", err
	}
	return stage, nil
}

var windowsEntries = map[string]bool{
	"VoxDrop.exe": true, "Desktop": true, "Engine": true, "windows": true, "tools": true,
	"DoverPackages": true, "assets": true, "Quellcode": true, "Installation.md": true,
	"LICENSE": true, "build-info.json": true,
}

func unzipWindows(archivePath, target string) error {
	bundle, err := zip.OpenReader(archivePath)
	if err != nil {
		return err
	}
	defer bundle.Close()
	var total uint64
	entries := make(map[string]bool)
	for _, entry := range bundle.File {
		name := strings.TrimSuffix(entry.Name, "/")
		if name == "VoxDrop" && entry.FileInfo().IsDir() {
			continue
		}
		if !strings.HasPrefix(name, "VoxDrop/") || name != path.Clean(name) ||
			strings.ContainsAny(name, `\:`) || !filepath.IsLocal(filepath.FromSlash(name)) ||
			(!entry.FileInfo().IsDir() && !entry.Mode().IsRegular()) {
			return errors.New("Das Windows-Update enthält einen ungültigen Dateipfad")
		}
		parts := strings.Split(name, "/")
		if !windowsEntries[parts[1]] {
			return errors.New("Das Update enthält Dateien außerhalb des VoxDrop-Programms")
		}
		for _, part := range parts {
			if strings.TrimRight(part, ". ") != part {
				return errors.New("Das Update enthält einen ungültigen Windows-Dateinamen")
			}
		}
		key := strings.ToLower(name)
		if entries[key] {
			return errors.New("Das Update enthält denselben Dateipfad mehrfach")
		}
		entries[key] = true
		if entry.UncompressedSize64 > uint64(feed.MaxPackage) || total+entry.UncompressedSize64 > 2*uint64(feed.MaxPackage) {
			return errors.New("Das entpackte Windows-Update überschreitet die zulässige Größe")
		}
		total += entry.UncompressedSize64
		destination := filepath.Join(target, filepath.FromSlash(name))
		if entry.FileInfo().IsDir() {
			if err := os.MkdirAll(destination, 0700); err != nil {
				return err
			}
		} else if err := extractFile(entry, destination); err != nil {
			return err
		}
	}
	return nil
}

func extractFile(entry *zip.File, destination string) error {
	if err := os.MkdirAll(filepath.Dir(destination), 0700); err != nil {
		return err
	}
	source, err := entry.Open()
	if err != nil {
		return err
	}
	defer source.Close()
	file, err := os.OpenFile(destination, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	_, copyErr := io.Copy(file, source)
	return errors.Join(copyErr, file.Close())
}

func stageBundle(app installation, stage string) (installation, error) {
	data, err := os.ReadFile(filepath.Join(stage, feed.Asset))
	if err != nil {
		return installation{}, err
	}
	release, err := trustedRelease(data)
	if err != nil {
		return installation{}, err
	}
	current, err := app.version()
	if err != nil {
		return installation{}, err
	}
	newer, err := feed.Newer(release.Version, current)
	entry, available := release.Packages[app.platform]
	if err != nil || !available || !newer {
		return installation{}, errors.New("Die vorbereitete Version passt nicht zur installierten VoxDrop-Version")
	}
	archivePath := filepath.Join(stage, "package.zip")
	archive, err := os.Open(archivePath)
	if err != nil {
		return installation{}, err
	}
	verifyErr := feed.VerifyPackage(archive, io.Discard, entry)
	archive.Close()
	if verifyErr != nil {
		return installation{}, verifyErr
	}
	extracted := filepath.Join(stage, "payload")
	candidate := installation{filepath.Join(extracted, "VoxDrop"), app.platform}
	if app.platform == "darwin-arm64" {
		candidate.path += ".app"
		err = exec.Command("/usr/bin/ditto", "-x", "-k", archivePath, extracted).Run()
		if err == nil {
			err = exec.Command("/usr/bin/codesign", "--verify", "--deep", "--strict", candidate.path).Run()
		}
	} else {
		err = unzipWindows(archivePath, extracted)
		if err == nil {
			for _, name := range []string{"VoxDrop.exe", "Desktop", "Engine", "windows", "tools"} {
				if _, err = os.Stat(filepath.Join(candidate.path, name)); err != nil {
					break
				}
			}
		}
	}
	if err != nil {
		return candidate, fmt.Errorf("Das Update-Paket konnte nicht vollständig vorbereitet werden: %w", err)
	}
	if version, err := candidate.version(); err != nil || version != release.Version {
		return candidate, errors.New("Die Version des entpackten Programms stimmt nicht mit dem Update überein")
	}
	return candidate, nil
}

func run(args []string) error {
	if len(args) < 2 {
		return errors.New("Aufruf: VoxDropUpdater check|prepare|apply PROGRAMM")
	}
	app, err := installedApp(args[1])
	if err != nil {
		return err
	}
	switch args[0] {
	case "check":
		return offer(app)
	case "prepare":
		if len(args) == 3 {
			stage, err := prepare(app, args[2])
			if err == nil {
				fmt.Print(stage)
			}
			return err
		}
	case "apply":
		if len(args) == 5 {
			return apply(app, args[2], args[3], args[4])
		}
	case "verify-local":
		if len(args) == 3 {
			_, err := stageBundle(app, args[2])
			return err
		}
	}
	return errors.New("Unvollständiger Update-Aufruf")
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
