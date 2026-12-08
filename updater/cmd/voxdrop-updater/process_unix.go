//go:build !windows

package main

import (
	"errors"
	"syscall"
	"time"
)

func waitUntilClosed(pid int, timeout time.Duration) error {
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		err := syscall.Kill(pid, 0)
		if errors.Is(err, syscall.ESRCH) {
			return nil
		}
		if err != nil {
			return err
		}
		time.Sleep(200 * time.Millisecond)
	}
	return errors.New("VoxDrop wurde für das Update nicht vollständig beendet")
}
