package xberg

import (
	"context"
	"sync"
	"time"
)

// requestCooldown tracks the latest admission time for one client rate limiter.
type requestCooldown struct {
	mu    sync.Mutex
	until time.Time
}

func (c *requestCooldown) extend(delay time.Duration) {
	until := time.Now().Add(delay)
	c.mu.Lock()
	if until.After(c.until) {
		c.until = until
	}
	c.mu.Unlock()
}

func (c *requestCooldown) wait(ctx context.Context) error {
	for {
		c.mu.Lock()
		remaining := time.Until(c.until)
		c.mu.Unlock()
		if remaining <= 0 {
			return ctx.Err()
		}
		if err := waitDelay(ctx, remaining); err != nil {
			return err
		}
	}
}
