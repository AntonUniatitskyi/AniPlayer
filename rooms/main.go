package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
)

type server struct {
	jwtSecret []byte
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
			if writeErr := wsjson.Write(r.Context(), c, Message{Type: "error", Text: "invalid json"}); writeErr != nil {
				return
			}
			continue
		}

		switch msg.Type {
		case "ping":
			err = wsjson.Write(r.Context(), c, Message{Type: "pong"})
		case "echo":
			err = wsjson.Write(r.Context(), c, Message{Type: "echo", Text: msg.Text})
		default:
			err = wsjson.Write(r.Context(), c, Message{Type: "error", Text: "unknown type"})
		}

		if err != nil {
			return
		}
	}

}

func main() {
	secret := os.Getenv("JWT_SIGNING_KEY")
	if secret == "" {
		log.Fatal("JWT_SIGNING_KEY is required")
	}

	srv := &server{
		jwtSecret: []byte(secret),
	}

	http.HandleFunc("/ws/", srv.wsHandler)
	log.Fatal(http.ListenAndServe(":8081", nil))
}
