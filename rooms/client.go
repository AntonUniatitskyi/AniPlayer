package main

import (
	"context"
	"sync"
	"time"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
)

type Client struct {
	conn      *websocket.Conn
	userID    string
	username  string
	send      chan Message
	closed    chan struct{}
	closeOnce sync.Once
}

const (
	writeTimeout = 10 * time.Second // одна запись или один ping
	flushTimeout = 2 * time.Second  // сброс очереди перед закрытием
	pingInterval = 25 * time.Second // меньше 60 с, иначе nginx рвёт тихие соединения
)

func newClient(conn *websocket.Conn, userID, username string) *Client {
	return &Client{
		conn:     conn,
		userID:   userID,
		username: username,
		send:     make(chan Message, 16),
		closed:   make(chan struct{}),
	}
}

// trySend никогда не блокируется. Канал send не закрывается никогда,
// поэтому паники "send on closed channel" быть не может.
func (c *Client) trySend(msg Message) bool {
	select {
	case <-c.closed:
		return false
	default:
	}

	select {
	case c.send <- msg:
		return true
	default:
		return false
	}
}

// close помечает клиента закрытым. Саму сеть закрывает writePump.
func (c *Client) close() {
	c.closeOnce.Do(func() {
		close(c.closed)
	})
}

func (c *Client) writePump(ctx context.Context) {
	ticker := time.NewTicker(pingInterval)
	defer ticker.Stop()
	// Как бы мы ни вышли, комната должна перестать считать клиента живым.
	defer c.close()

	for {
		select {
		case <-ctx.Done():
			c.conn.CloseNow()
			return

		case <-c.closed:
			c.flushAndClose(ctx)
			return

		case msg := <-c.send:
			if !c.write(ctx, msg) {
				c.conn.CloseNow()
				return
			}

		case <-ticker.C:
			pingCtx, cancel := context.WithTimeout(ctx, writeTimeout)
			err := c.conn.Ping(pingCtx)
			cancel()
			if err != nil {
				c.conn.CloseNow()
				return
			}
		}
	}
}

func (c *Client) write(ctx context.Context, msg Message) bool {
	writeCtx, cancel := context.WithTimeout(ctx, writeTimeout)
	defer cancel()
	return wsjson.Write(writeCtx, c.conn, msg) == nil
}

func (c *Client) flushAndClose(ctx context.Context) {
	flushCtx, cancel := context.WithTimeout(ctx, flushTimeout)
	defer cancel()

	for {
		select {
		case msg := <-c.send:
			if wsjson.Write(flushCtx, c.conn, msg) != nil {
				c.conn.CloseNow()
				return
			}
		default:
			_ = c.conn.Close(websocket.StatusNormalClosure, "")
			return
		}
	}
}
