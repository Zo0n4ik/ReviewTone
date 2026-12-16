"""Восемь учебных задач ООП. Студент: Астафьев Игорь Сергеевич."""
from abc import ABC, abstractmethod
from dataclasses import dataclass,asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
import cmath,json,math,secrets,string

def number(x):
    v=float(x)
    if not math.isfinite(v):raise ValueError('Число должно быть конечным')
    return v

def money(x):
    v=Decimal(str(x))
    if not v.is_finite() or v<0:raise ValueError('Сумма должна быть конечной и неотрицательной')
    return v

class Account:
    def __init__(self,owner,account_number,interest_percent=0,opened_on=None,balance=0):
        self.change_owner(owner);self.account_number=str(account_number)
        if not self.account_number:raise ValueError('Нужен номер счёта')
        self.interest_percent=money(interest_percent);self.opened_on=opened_on or date.today()
        if not isinstance(self.opened_on,date):raise ValueError('Нужна дата открытия')
        self._balance=money(balance)
    @property
    def balance(self):return self._balance
    def change_owner(self,name):
        if not isinstance(name,str) or not name.strip():raise ValueError('Нужна фамилия')
        self.owner=name.strip()
    def deposit(self,amount):self._balance+=money(amount);return self.balance
    def withdraw(self,amount):
        amount=money(amount)
        if amount>self.balance:raise ValueError('Недостаточно средств')
        self._balance-=amount;return self.balance
    def accrue_interest(self):
        """Одно начисление по заданной ставке. Период ставки определяется условием пользователя."""
        self._balance+=self.balance*self.interest_percent/Decimal(100);return self.balance
    def to_dollars(self,rubles_per_dollar):
        rate=money(rubles_per_dollar)
        if rate==0:raise ValueError('Курс должен быть положительным')
        return self.balance/rate

@dataclass
class QuadraticEquation:
    a:float
    b:float
    c:float
    def solve(self):
        a,b,c=map(number,(self.a,self.b,self.c))
        if a==0:
            if b!=0:return (-c/b,)
            if c==0:raise ValueError('Бесконечно много решений')
            return ()
        d=cmath.sqrt(b*b-4*a*c)
        roots=((-b+d)/(2*a),(-b-d)/(2*a))
        return tuple(v.real if abs(v.imag)<1e-12 else v for v in roots)

@dataclass(frozen=True)
class ComplexNumber:
    real:float=0
    imag:float=0
    def __post_init__(self):number(self.real);number(self.imag)
    def __add__(self,other):return ComplexNumber(self.real+other.real,self.imag+other.imag)
    def __sub__(self,other):return ComplexNumber(self.real-other.real,self.imag-other.imag)
    def __mul__(self,other):return ComplexNumber(self.real*other.real-self.imag*other.imag,self.real*other.imag+self.imag*other.real)
    def __str__(self):return f'{self.real:g}{self.imag:+g}i'

@dataclass(frozen=True)
class Vector3:
    start:tuple
    end:tuple
    def __post_init__(self):
        if len(self.start)!=3 or len(self.end)!=3:raise ValueError('Нужны трёхмерные концы вектора')
        for x in (*self.start,*self.end):number(x)
    @property
    def coordinates(self):return tuple(b-a for a,b in zip(self.start,self.end))
    @classmethod
    def from_coordinates(cls,coordinates):return cls((0.,0.,0.),tuple(coordinates))
    def __add__(self,other):return self.from_coordinates(a+b for a,b in zip(self.coordinates,other.coordinates))
    def __sub__(self,other):return self.from_coordinates(a-b for a,b in zip(self.coordinates,other.coordinates))
    def dot(self,other):return sum(a*b for a,b in zip(self.coordinates,other.coordinates))
    def length(self):return math.sqrt(self.dot(self))
    def angle(self,other):
        denominator=self.length()*other.length()
        if denominator==0:raise ValueError('Угол с нулевым вектором не определён')
        return math.acos(max(-1,min(1,self.dot(other)/denominator)))

class PasswordManager:
    @staticmethod
    def is_safe(password):
        return isinstance(password,str) and len(password)>=10 and any(c in string.ascii_lowercase for c in password) and any(c in string.ascii_uppercase for c in password) and any(c in string.digits for c in password)
    @staticmethod
    def generate(length=14):
        if type(length) is not int or length<10:raise ValueError('Минимальная длина 10')
        chars=[secrets.choice(string.ascii_lowercase),secrets.choice(string.ascii_uppercase),secrets.choice(string.digits)]
        alphabet=string.ascii_letters+string.digits+'!@#$%&*'
        chars +=[secrets.choice(alphabet) for _ in range(length-3)]
        secrets.SystemRandom().shuffle(chars)
        return ''.join(chars)

class Shape(ABC):
    def __init__(self,x=0,y=0):self.x=number(x);self.y=number(y)
    def move(self,dx,dy):self.x+=number(dx);self.y+=number(dy)
    @staticmethod
    def positive(v):
        v=number(v)
        if v<=0:raise ValueError('Размер должен быть положительным')
        return v
    @abstractmethod
    def area(self):...
    @abstractmethod
    def resize(self,factor):...
class Circle(Shape):
    def __init__(self,radius,x=0,y=0):super().__init__(x,y);self.radius=self.positive(radius)
    def area(self):return math.pi*self.radius**2
    def resize(self,factor):self.radius*=self.positive(factor)
class Rectangle(Shape):
    def __init__(self,width,height,x=0,y=0):super().__init__(x,y);self.width=self.positive(width);self.height=self.positive(height)
    def area(self):return self.width*self.height
    def resize(self,factor):factor=self.positive(factor);self.width*=factor;self.height*=factor
class Square(Rectangle):
    def __init__(self,side,x=0,y=0):super().__init__(side,side,x,y)
    @property
    def side(self):return self.width

@dataclass
class Product:
    name:str
    price:Decimal
    weight_kg:float=0
    def __post_init__(self):
        self.price=money(self.price);self.weight_kg=number(self.weight_kg)
        if not self.name or self.weight_kg<0:raise ValueError('Некорректный товар')
@dataclass
class Food(Product):
    best_before:date|None=None
@dataclass
class Electronics(Product):
    warranty_months:int=12
class ProductGroup:
    def __init__(self):self.items=[]
    def add(self,product,quantity=1):
        if not isinstance(product,Product) or type(quantity) is not int or quantity<=0:raise ValueError('Нужны товар и положительное количество')
        self.items.append((product,quantity))
    def total(self):return sum((p.price*q for p,q in self.items),Decimal(0))
    def weight(self):return sum(p.weight_kg*q for p,q in self.items)

@dataclass
class Student:
    id:int
    surname:str
    name:str
    patronymic:str
    birth_date:date
    address:str
    phone:str
    faculty:str
    course:int
    group:str
    average:float
    def __post_init__(self):
        if not 0<=number(self.average)<=5 or self.course<1:raise ValueError('Некорректный курс или средний балл')
    def scholarship(self):
        """Учебное правило, поскольку размеры стипендии в задании не заданы."""
        return 5000 if self.average==5 else 3000 if self.average>=4 else 0
    @staticmethod
    def by_faculty(students,faculty):return [s for s in students if s.faculty==faculty]
    @staticmethod
    def grouped(students):
        result={}
        for s in students:result.setdefault((s.faculty,s.course),[]).append(s)
        return result
    @staticmethod
    def born_after(students,year):return [s for s in students if s.birth_date.year>year]
    @staticmethod
    def by_group(students,group):return [s for s in students if s.group==group]
    @staticmethod
    def export_json(students,path):
        data=[]
        for s in students:
            row=asdict(s);row['birth_date']=s.birth_date.isoformat();data.append(row)
        Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    @staticmethod
    def import_json(path):
        rows=json.loads(Path(path).read_text(encoding='utf-8'))
        return [Student(**(row|{'birth_date':date.fromisoformat(row['birth_date'])})) for row in rows]
