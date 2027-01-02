#ifndef M_H
#define M_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
enum json_kind { JSON_NULL, JSON_NUMBER, JSON_STRING, JSON_ARRAY };
struct json { enum json_kind kind; union { long number; const char *string; struct { struct json *items; size_t count; } array; } as; };
size_t json_depth(const struct json *json);
#endif
