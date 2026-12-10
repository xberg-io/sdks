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

func (c *requestCooldown) deadline() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.until
}

func (c *requestCooldown) wait(ctx context.Context, jitter time.Duration) error {
	if !c.deadline().After(time.Now()) {
		return ctx.Err()
	}
	for {
		remaining := time.Until(c.deadline().Add(jitter))
		if remaining <= 0 {
			return ctx.Err()
		}
		if err := waitDelay(ctx, remaining); err != nil {
			return err
		}
	}
}
