CREATE TABLE IF NOT EXISTS sales (
  id INT PRIMARY KEY AUTO_INCREMENT,
  region VARCHAR(50) NOT NULL,
  amount DECIMAL(12,2) NOT NULL,
  sale_date DATE NOT NULL,
  product VARCHAR(100) NOT NULL,
  INDEX idx_region (region),
  INDEX idx_sale_date (sale_date)
);