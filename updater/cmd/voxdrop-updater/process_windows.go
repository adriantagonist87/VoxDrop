package main

import (
	"errors"
	"syscall"
	"time"
)

func waitUntilClosed(pid int, timeout time.Duration) error {
	const synchronize = 0x00100000
	handle, err := syscall.OpenProcess(synchronize, false, uint32(pid))
	if errors.Is(err, syscall.Errno(87)) { // ERROR_INVALID_PARAMETER: process has already ended.
		return nil
	}
	if err != nil {
		return err
	}
	defer syscall.CloseHandle(handle)
	result, err := syscall.WaitForSingleObject(handle, uint32(timeout.Milliseconds()))
	if err != nil {
		return err
	}
	if result != syscall.WAIT_OBJECT_0 {
		return errors.New("VoxDrop wurde für das Update nicht vollständig beendet")
	}
	return nil
}
