package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/coder/websocket"
	"github.com/coder/websocket/wsjson"
	"github.com/golang-jwt/jwt/v5"
)

type AuthClaims struct {
	UserID    string `json:"user_id"`
	Username  string `json:"username"`
	TokenType string `json:"token_type"`
	jwt.RegisteredClaims
}

func (s *server) parseToken(tokenStr string) (*AuthClaims, error) {
	claims := &AuthClaims{}
	token, err := jwt.ParseWithClaims(
		tokenStr,
		claims,
		func(t *jwt.Token) (any, error) {
			return s.jwtSecret, nil
		},
		jwt.WithValidMethods([]string{"HS256"}),
		jwt.WithExpirationRequired(),
	)
	if err != nil {
		return nil, fmt.Errorf("invalid token: %w", err)
	}
	if !token.Valid {
		return nil, errors.New("invalid token")
	}
	if claims.TokenType != "access" {
		return nil, errors.New("wrong token type")
	}
	if claims.UserID == "" || claims.Username == "" {
		return nil, errors.New("missing user claims")
	}
	return claims, nil
}

func (s *server) authenticate(ctx context.Context, c *websocket.Conn) (*AuthClaims, error) {
	authCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()

	_, data, err := c.Read(authCtx)
	if err != nil {
		return nil, err
	}

	var msg Message
	if err := json.Unmarshal(data, &msg); err != nil {
		_ = wsjson.Write(authCtx, c, Message{Type: "error", Text: "invalid json"})
		return nil, err
	}

	if msg.Type != "auth" || msg.Token == "" {
		_ = wsjson.Write(authCtx, c, Message{Type: "error", Text: "unauthorized"})
		return nil, errors.New("auth message required")
	}

	claims, err := s.parseToken(msg.Token)
	if err != nil {
		_ = wsjson.Write(authCtx, c, Message{Type: "error", Text: "unauthorized"})
		return nil, err
	}

	if err := wsjson.Write(authCtx, c, Message{
		Type: "auth_ok",
		Text: claims.Username,
	}); err != nil {
		return nil, err
	}

	return claims, nil
}
