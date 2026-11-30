# API quick reference

## Register first school admin
POST `/api/v1/auth/register`
```json
{
  "email": "admin@example.com",
  "password": "ChangeMe123!",
  "full_name": "School Admin",
  "school_name": "Demo School"
}
```

## Login
POST `/api/v1/auth/login` as form data:
- username: admin@example.com
- password: ChangeMe123!

Use `access_token` in the Authorization header:
`Bearer <access_token>`

## Create student
POST `/api/v1/students`
```json
{
  "admission_number": "STU-001",
  "full_name": "Ayesha Khan",
  "class_name": "Grade 6"
}
```

## Create conversation
POST `/api/v1/chat/conversations`
```json
{"title": "Grade 6 Parents", "kind": "group"}
```

## Send message
POST `/api/v1/chat/conversations/{id}/messages`
```json
{"content": "Welcome to the class board."}
```
