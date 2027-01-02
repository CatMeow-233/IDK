#include "m.h"
int main(void){uint8_t b[8];struct message m;return message_write(b,sizeof b,1,2,3)!=8||message_read(&m,b,8)||m.id!=3;}
