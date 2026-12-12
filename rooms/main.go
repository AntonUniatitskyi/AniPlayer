package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
	"strings"
	"sync"

	"github.com/coder/websocket"
)

type server struct {
	jwtSecret []byte
	mu        sync.Mutex // защищает rooms и Room.refs
	rooms     map[string]*Room
}

const (
	maxRooms          = 200
	maxClientsPerRoom = 50
	maxRoomIDLen      = 64
)

func (s *server) joinRoom(roomID string, c *Client) (*Room, string) {
	s.mu.Lock()
	r, ok := s.rooms[roomID]
	if !ok {
		if len(s.rooms) >= maxRooms {
			s.mu.Unlock()
			return nil, "server room limit reached"
		}
		r = newRoom(roomID)
		s.rooms[roomID] = r
		go r.run()
	}

	if r.refs >= maxClientsPerRoom {
		s.mu.Unlock()
		return nil, "room is full"
	}

	r.refs++
	s.mu.Unlock()

	// Мы держим ссылку (refs > 0), значит комната не может остановиться,
	// и отправка в events безопасна.
	r.events <- roomEvent{kind: eventJoin, client: c}
	return r, ""
}

func (s *server) leaveRoom(r *Room, c *Client) {
	if r == nil {
		return
	}

	// Сначала сообщаем комнате (пока держим ссылку), потом отпускаем ссылку.
	r.events <- roomEvent{kind: eventLeave, client: c}

	s.mu.Lock()
	r.refs--
	if r.refs <= 0 {
		delete(s.rooms, r.id)
		close(r.stop)
	}
	s.mu.Unlock()
}

func (s *server) wsHandler(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"localhost:*"},
	})
	if err != nil {
		return
	}
	defer c.CloseNow()

	claims, err := s.authenticate(r.Context(), c)
	if err != nil {
		log.Printf("auth failed: %v", err)
		_ = c.Close(websocket.StatusPolicyViolation, "unauthorized")
		return
	}
	log.Printf("authenticated: %s (id=%s)", claims.Username, claims.UserID)

	client := newClient(c, claims.UserID, claims.Username)
	go client.writePump(r.Context())
	defer client.close()

	var currentRoom *Room
	defer func() {
		s.leaveRoom(currentRoom, client)
	}()

	for {
		var msg Message

		_, data, err := c.Read(r.Context())
		if err != nil {
			if websocket.CloseStatus(err) == -1 {
				log.Printf("read error: %v", err)
			}
			return
		}

		if err = json.Unmarshal(data, &msg); err != nil {
			if !client.trySend(Message{Type: "error", Text: "invalid json"}) {
				return
			}
			continue
		}

		switch msg.Type {
		case "ping":
			if !client.trySend(Message{Type: "pong"}) {
				return
			}

		case "join":
			if msg.Room == "" || len(msg.Room) > maxRoomIDLen || strings.TrimSpace(msg.Room) == "" {
				if !client.trySend(Message{Type: "error", Text: "invalid room"}) {
					return
				}
				continue
			}
			if currentRoom != nil && currentRoom.id == msg.Room {
				if !client.trySend(Message{Type: "error", Text: "already in this room"}) {
					return
				}
				continue
			}

			s.leaveRoom(currentRoom, client)
			currentRoom = nil

			room, errText := s.joinRoom(msg.Room, client)
			if errText != "" {
				if !client.trySend(Message{Type: "error", Text: errText}) {
					return
				}
				continue
			}
			currentRoom = room

		default:
			if !client.trySend(Message{Type: "error", Text: "unknown type"}) {
				return
			}
		}
	}
}

func main() {
	secret := strings.TrimSpace(os.Getenv("JWT_SIGNING_KEY"))
	if secret == "" {
		log.Fatal("JWT_SIGNING_KEY is required")
	}

	srv := &server{
		jwtSecret: []byte(secret),
		rooms:     make(map[string]*Room),
	}

	http.HandleFunc("/ws/", srv.wsHandler)
	log.Fatal(http.ListenAndServe(":8081", nil))
}
