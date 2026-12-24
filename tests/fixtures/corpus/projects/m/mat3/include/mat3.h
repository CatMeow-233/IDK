#ifndef MAT3_H
#define MAT3_H

#include <stdint.h>

typedef struct {
    int32_t m[3][3];
} mat3;

mat3 mat3_identity(void);
mat3 mat3_transpose(mat3 a);
mat3 mat3_mul(mat3 a, mat3 b);

#endif
